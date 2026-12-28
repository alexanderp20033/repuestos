# -*- coding: utf-8 -*-
import base64
import json
import logging
import re
import urllib.parse
from xml.sax.saxutils import escape as xml_escape

from markupsafe import Markup
from odoo import http, _
from odoo.http import request
from odoo.addons.mirepuestos_marketplace.models.part_spec import (
    CONDITION_SELECTION,
    SECTOR_SELECTION,
    STOCK_STATUS_SELECTION,
    normalize_part_number,
)
from odoo.addons.mirepuestos_marketplace.models.res_partner import (
    RIF_REGEX,
    normalize_rif,
    normalize_whatsapp,
)
from odoo.addons.mirepuestos_marketplace.models.mirepuestos_catalog import slugify_text

_logger = logging.getLogger(__name__)

ALLOWED_IMAGE_MIMES = {'image/jpeg', 'image/png', 'image/webp', 'image/gif'}
MAX_UPLOAD_BYTES = 5 * 1024 * 1024  # 5 MB por imagen


class MirepuestosPortalController(http.Controller):

    def _base_url(self):
        website = getattr(request.env, 'website', None)
        if website and website.domain:
            return website.domain.rstrip('/')
        return request.httprequest.url_root.rstrip('/')

    def _safe_json_ld(self, raw_json_str):
        """Marca el JSON-LD como Markup seguro para evitar escape HTML &#34; y prevenir </script>."""
        if not raw_json_str:
            return ''
        return Markup(raw_json_str.replace('</', '<\\/'))

    def _build_faq_json_ld(self, faqs):
        if not faqs:
            return ''
        data = {
            "@context": "https://schema.org",
            "@type": "FAQPage",
            "mainEntity": [
                {
                    "@type": "Question",
                    "name": f.question,
                    "acceptedAnswer": {
                        "@type": "Answer",
                        "text": f.answer,
                    },
                }
                for f in faqs
            ],
        }
        return self._safe_json_ld(json.dumps(data, ensure_ascii=False))

    def _get_common_facets(self):
        env = request.env
        sectors = env['mirepuestos.sector'].sudo().search([('active', '=', True)])
        states = env['mirepuestos.venezuela.state'].sudo().search([('active', '=', True)])
        cities = env['mirepuestos.venezuela.city'].sudo().search([('active', '=', True)])
        brands = env['mirepuestos.part.brand'].sudo().search([('active', '=', True)])
        payment_methods = env['mirepuestos.payment.method'].sudo().search([('active', '=', True)])
        vendors = env['res.partner'].sudo().search([
            ('is_mirepuestos_vendor', '=', True),
            ('lifecycle_status', 'in', ('active', 'to_confirm')),
        ], order='verification_status desc, name asc', limit=100)
        return {
            'sectors': sectors,
            'states': states,
            'cities': cities,
            'brands': brands,
            'payment_methods': payment_methods,
            'vendors': vendors,
            'conditions': CONDITION_SELECTION,
            'stock_statuses': STOCK_STATUS_SELECTION,
        }

    def _get_digitalca_whatsapp_url(self, msg='Hola Digitalca, quiero registrar/verificar mi tienda en mirepuestos.com y conocer Odoo by Digitalca.'):
        raw = request.env['ir.config_parameter'].sudo().get_str('mirepuestos.digitalca_whatsapp', '+584245675587')
        digits = normalize_whatsapp(raw) or '584245675587'
        return f"https://wa.me/{digits}?text={urllib.parse.quote(msg)}"

    # ─── HOME / PORTAL PRINCIPAL ──────────────────────────────────────────────
    @http.route('/', type='http', auth='public', website=True, sitemap=True)
    def mirepuestos_home(self, **kwargs):
        env = request.env
        base_url = self._base_url()
        facets = self._get_common_facets()
        featured_parts = env['mirepuestos.part.spec'].sudo().search([
            ('is_published', '=', True),
            ('lifecycle_status', 'in', ('active', 'to_confirm')),
            ('vendor_id.lifecycle_status', 'in', ('active', 'to_confirm')),
        ], order='last_price_update desc, id desc', limit=8)

        featured_vendors = env['res.partner'].sudo().search([
            ('is_mirepuestos_vendor', '=', True),
            ('lifecycle_status', 'in', ('active', 'to_confirm')),
        ], order='verification_status desc, accepts_cashea desc, id desc', limit=6)

        lara_state = env['mirepuestos.venezuela.state'].sudo().search([('slug', '=', 'lara')], limit=1)
        lara_cities = lara_state.city_ids if lara_state else env['mirepuestos.venezuela.city'].sudo().browse()

        home_faqs = env['mirepuestos.sector.faq'].sudo().search([('active', '=', True)], order='sequence asc, id asc', limit=6)
        bcv_rate = env['mirepuestos.part.spec'].sudo()._get_effective_ves_rate()

        values = {
            **facets,
            'featured_parts': featured_parts,
            'featured_vendors': featured_vendors,
            'lara_cities': lara_cities,
            'home_faqs': home_faqs,
            'bcv_rate': bcv_rate,
            'total_parts': env['mirepuestos.part.spec'].sudo().search_count([
                ('is_published', '=', True),
                ('lifecycle_status', 'in', ('active', 'to_confirm')),
            ]),
            'total_vendors': env['res.partner'].sudo().search_count([
                ('is_mirepuestos_vendor', '=', True),
                ('lifecycle_status', 'in', ('active', 'to_confirm')),
            ]),
            'digitalca_wa_url': self._get_digitalca_whatsapp_url(),
            'canonical_url': f"{base_url}/",
            'mp_meta_title': 'mirepuestos.com — Repuestos Verificados en Venezuela sin Comisiones | Barquisimeto, Cabudare y Lara',
            'mp_meta_description': 'Como Mercado Libre, pero sin cobrar comisión; como Facebook Marketplace, pero solo de empresas verificadas. Busca repuestos por OEM, Cashea, ciudad y sector en Venezuela.',
            'mp_json_ld': self._build_faq_json_ld(home_faqs),
            'mp_no_index': False,
        }
        return request.render('mirepuestos_marketplace.portal_home', values)

    # ─── BÚSQUEDA FACETADA Y URLs CANÓNICAS ───────────────────────────────────
    def _render_catalog(self, canonical_path='/repuestos', page_title=None, page_desc=None,
                        extra_json_ld='', active_sector_rec=None, active_state_rec=None,
                        active_city_rec=None, active_brand_rec=None, forced_oem=None, **kw):
        env = request.env
        base_url = self._base_url()
        facets = self._get_common_facets()

        q = (forced_oem or kw.get('q') or '').strip()
        sector_slug = (active_sector_rec.slug if active_sector_rec else kw.get('sector') or '').strip()
        state_slug = (active_state_rec.slug if active_state_rec else kw.get('state') or '').strip()
        city_slug = (active_city_rec.slug if active_city_rec else kw.get('city') or '').strip()
        brand_slug = (active_brand_rec.slug if active_brand_rec else kw.get('brand') or '').strip()
        vendor_slug = (kw.get('vendor') or '').strip()
        cashea = str(kw.get('cashea') or '').lower() in ('1', 'true', 'on', 'yes')
        verified = str(kw.get('verified') or '').lower() in ('1', 'true', 'on', 'yes')
        condition = (kw.get('condition') or '').strip()
        stock = (kw.get('stock') or '').strip()
        voltage_v = (kw.get('voltage_v') or '').strip()
        btu_capacity = (kw.get('btu_capacity') or '').strip()
        refrigerant_type = (kw.get('refrigerant_type') or '').strip()
        diameter_mm = (kw.get('diameter_mm') or '').strip()
        thread_spec = (kw.get('thread_spec') or '').strip()
        material = (kw.get('material') or '').strip()
        sort_by = (kw.get('sort') or 'fresh').strip()
        try:
            page = max(1, int(kw.get('page', 1)))
        except (TypeError, ValueError):
            page = 1
        per_page = 18

        domain = [
            ('is_published', '=', True),
            ('lifecycle_status', 'in', ('active', 'to_confirm')),
            ('vendor_id.lifecycle_status', 'in', ('active', 'to_confirm')),
        ]

        if sector_slug:
            sec = active_sector_rec or env['mirepuestos.sector'].sudo().search([
                '|', ('slug', '=', sector_slug), ('code', '=', sector_slug)
            ], limit=1)
            if sec:
                active_sector_rec = sec
                domain.append(('sector', '=', sec.code))
        if state_slug:
            st = active_state_rec or env['mirepuestos.venezuela.state'].sudo().search([('slug', '=', state_slug)], limit=1)
            if st:
                active_state_rec = st
                domain.append(('vendor_state_id', '=', st.id))
        if city_slug:
            ct = active_city_rec or env['mirepuestos.venezuela.city'].sudo().search([('slug', '=', city_slug)], limit=1)
            if ct:
                active_city_rec = ct
                domain.append(('vendor_city_id', '=', ct.id))
        if brand_slug:
            br = active_brand_rec or env['mirepuestos.part.brand'].sudo().search([('slug', '=', brand_slug)], limit=1)
            if br:
                active_brand_rec = br
                domain.append(('part_brand_id', '=', br.id))
        if vendor_slug:
            vn = env['res.partner'].sudo().search([
                ('is_mirepuestos_vendor', '=', True),
                '|', ('vendor_slug', '=', vendor_slug), ('id', '=', int(vendor_slug) if vendor_slug.isdigit() else 0),
            ], limit=1)
            if vn:
                domain.append(('vendor_id', '=', vn.id))
        if cashea:
            domain.append(('vendor_accepts_cashea', '=', True))
        if verified:
            domain.append(('vendor_verification_status', 'in', ('basic_verified', 'premium_verified')))
        if condition in dict(CONDITION_SELECTION):
            domain.append(('condition', '=', condition))
        if stock in dict(STOCK_STATUS_SELECTION):
            domain.append(('stock_status', '=', stock))
        if voltage_v.isdigit():
            domain.append(('voltage_v', '=', int(voltage_v)))
        if btu_capacity.isdigit():
            domain.append(('btu_capacity', '=', int(btu_capacity)))
        if refrigerant_type:
            domain.append(('refrigerant_type', 'ilike', refrigerant_type))
        if diameter_mm:
            try:
                domain.append(('diameter_mm', '=', float(diameter_mm)))
            except ValueError:
                pass
        if thread_spec:
            domain.append(('thread_spec', 'ilike', thread_spec))
        if material:
            domain.append(('material', 'ilike', material))

        if q:
            q_norm = normalize_part_number(q)
            or_terms = [
                ('name', 'ilike', q),
                ('oem_part_number', 'ilike', q),
                ('cross_references', 'ilike', q),
                ('compatible_makes', 'ilike', q),
                ('compatible_models', 'ilike', q),
                ('engine_or_chassis', 'ilike', q),
                ('part_brand_id.name', 'ilike', q),
                ('vendor_id.name', 'ilike', q),
            ]
            if q_norm:
                or_terms.append(('part_number_normalized', 'ilike', q_norm))
                or_terms.append(('cross_references_normalized', 'ilike', q_norm))
            domain.extend(['|'] * (len(or_terms) - 1))
            domain.extend(or_terms)

        order_map = {
            'fresh': 'last_price_update desc, id desc',
            'price_asc': 'price_usd_ref asc, id desc',
            'price_desc': 'price_usd_ref desc, id desc',
        }
        order = order_map.get(sort_by, 'last_price_update desc, id desc')

        PartSpec = env['mirepuestos.part.spec'].sudo()
        total = PartSpec.search_count(domain)
        parts = PartSpec.search(domain, order=order, limit=per_page, offset=(page - 1) * per_page)
        total_pages = max(1, (total + per_page - 1) // per_page)

        # SEO: noindex si faceta/búsqueda devuelve 0 resultados o demasiadas facetas libres
        has_empty_results = (total == 0)
        is_noindex = has_empty_results

        if not page_title:
            title_bits = ['Catálogo de Repuestos Verificados']
            if active_sector_rec:
                title_bits.append(active_sector_rec.name)
            if active_brand_rec:
                title_bits.append(active_brand_rec.name)
            if active_city_rec:
                title_bits.append(active_city_rec.name)
            elif active_state_rec:
                title_bits.append(active_state_rec.name)
            else:
                title_bits.append('Venezuela')
            if q:
                title_bits.append(f"«{q}»")
            page_title = ' | '.join(title_bits) + ' — mirepuestos.com'

        if not page_desc:
            if active_sector_rec and active_sector_rec.seo_description:
                page_desc = active_sector_rec.seo_description
            else:
                page_desc = 'Busca y compara repuestos por número de parte OEM, equivalencias, marca, Cashea y ubicación en Venezuela con tiendas verificadas.'

        if not extra_json_ld and active_sector_rec and active_sector_rec.faq_ids:
            extra_json_ld = self._build_faq_json_ld(active_sector_rec.faq_ids.filtered('active'))

        values = {
            **facets,
            'parts': parts,
            'total': total,
            'page': page,
            'total_pages': total_pages,
            'q': q,
            'active_sector': sector_slug,
            'active_sector_rec': active_sector_rec,
            'active_state': state_slug,
            'active_state_rec': active_state_rec,
            'active_city': city_slug,
            'active_city_rec': active_city_rec,
            'active_brand': brand_slug,
            'active_brand_rec': active_brand_rec,
            'active_vendor': vendor_slug,
            'cashea': cashea,
            'verified': verified,
            'active_condition': condition,
            'active_stock': stock,
            'voltage_v': voltage_v,
            'btu_capacity': btu_capacity,
            'refrigerant_type': refrigerant_type,
            'diameter_mm': diameter_mm,
            'thread_spec': thread_spec,
            'material': material,
            'sort_by': sort_by,
            'canonical_url': f"{base_url}{canonical_path}",
            'mp_meta_title': page_title,
            'mp_meta_description': page_desc,
            'mp_json_ld': extra_json_ld,
            'mp_no_index': is_noindex,
            'digitalca_wa_url': self._get_digitalca_whatsapp_url(),
        }
        return request.render('mirepuestos_marketplace.portal_catalog', values)

    @http.route('/repuestos', type='http', auth='public', website=True, sitemap=True)
    def catalog_main(self, **kw):
        return self._render_catalog(canonical_path='/repuestos', **kw)

    @http.route('/repuestos/sector/<string:sector_slug>', type='http', auth='public', website=True, sitemap=False)
    def catalog_by_sector(self, sector_slug, **kw):
        sec = request.env['mirepuestos.sector'].sudo().search([('slug', '=', sector_slug)], limit=1)
        if not sec:
            raise request.not_found()
        return self._render_catalog(
            canonical_path=f"/repuestos/sector/{sec.slug}",
            active_sector_rec=sec,
            **kw,
        )

    @http.route('/repuestos/estado/<string:state_slug>', type='http', auth='public', website=True, sitemap=False)
    def catalog_by_state(self, state_slug, **kw):
        st = request.env['mirepuestos.venezuela.state'].sudo().search([('slug', '=', state_slug)], limit=1)
        if not st:
            raise request.not_found()
        return self._render_catalog(
            canonical_path=f"/repuestos/estado/{st.slug}",
            active_state_rec=st,
            **kw,
        )

    @http.route('/repuestos/estado/<string:state_slug>/<string:city_slug>', type='http', auth='public', website=True, sitemap=False)
    def catalog_by_city(self, state_slug, city_slug, **kw):
        st = request.env['mirepuestos.venezuela.state'].sudo().search([('slug', '=', state_slug)], limit=1)
        ct = request.env['mirepuestos.venezuela.city'].sudo().search([
            ('slug', '=', city_slug), ('state_id', '=', st.id if st else 0)
        ], limit=1)
        if not st or not ct:
            raise request.not_found()
        return self._render_catalog(
            canonical_path=f"/repuestos/estado/{st.slug}/{ct.slug}",
            active_state_rec=st,
            active_city_rec=ct,
            **kw,
        )

    @http.route('/repuestos/marca/<string:brand_slug>', type='http', auth='public', website=True, sitemap=False)
    def catalog_by_brand(self, brand_slug, **kw):
        br = request.env['mirepuestos.part.brand'].sudo().search([('slug', '=', brand_slug)], limit=1)
        if not br:
            raise request.not_found()
        return self._render_catalog(
            canonical_path=f"/repuestos/marca/{br.slug}",
            active_brand_rec=br,
            **kw,
        )

    @http.route('/repuestos/oem/<string:oem_code>', type='http', auth='public', website=True, sitemap=False)
    def catalog_by_oem(self, oem_code, **kw):
        clean = normalize_part_number(oem_code)
        return self._render_catalog(
            canonical_path=f"/repuestos/oem/{clean or oem_code}",
            forced_oem=oem_code,
            page_title=f"Repuesto OEM {oem_code} y Equivalencias en Venezuela — mirepuestos.com",
            **kw,
        )

    # ─── FICHA TÉCNICA DE REPUESTO (GEO + JSON-LD Product) ────────────────────
    @http.route('/repuesto/<string:part_slug>', type='http', auth='public', website=True, sitemap=False)
    def part_detail(self, part_slug, **kw):
        PartSpec = request.env['mirepuestos.part.spec'].sudo()
        part = PartSpec.search([('slug', '=', part_slug), ('is_published', '=', True)], limit=1)
        if not part and part_slug.isdigit():
            part = PartSpec.search([('id', '=', int(part_slug)), ('is_published', '=', True)], limit=1)
        if not part:
            raise request.not_found()

        base_url = self._base_url()
        related_parts = PartSpec.search([
            ('id', '!=', part.id),
            ('is_published', '=', True),
            ('lifecycle_status', 'in', ('active', 'to_confirm')),
            '|',
            ('sector', '=', part.sector),
            ('part_brand_id', '=', part.part_brand_id.id if part.part_brand_id else 0),
        ], limit=4)

        is_paused = (
            part.lifecycle_status == 'paused_commercial'
            or part.vendor_id.lifecycle_status == 'paused_commercial'
        )
        sector_rec = request.env['mirepuestos.sector'].sudo().search([('code', '=', part.sector)], limit=1)
        q_param = urllib.parse.quote(kw.get('q', '')) if kw.get('q') else ''

        values = {
            'part': part,
            'sector_rec': sector_rec,
            'typed_specs': part.get_typed_specs(),
            'cross_refs': part.get_cross_refs_list(),
            'related_parts': related_parts,
            'q_param': q_param,
            'canonical_url': f"{base_url}/repuesto/{part.slug or part.id}",
            'mp_meta_title': f"{part.name}{' — OEM ' + part.oem_part_number if part.oem_part_number else ''} | mirepuestos.com",
            'mp_meta_description': (part.geo_summary_text or part.name)[:160],
            'mp_json_ld': self._safe_json_ld(part.get_product_json_ld(base_url=base_url)),
            'mp_no_index': is_paused,
            'digitalca_wa_url': self._get_digitalca_whatsapp_url(),
        }
        return request.render('mirepuestos_marketplace.portal_part_detail', values)

    # ─── DIRECTORIO Y PERFIL DE TIENDAS VERIFICADAS ───────────────────────────
    @http.route('/tiendas', type='http', auth='public', website=True, sitemap=True)
    def vendors_directory(self, **kw):
        env = request.env
        base_url = self._base_url()
        facets = self._get_common_facets()
        q = (kw.get('q') or '').strip()
        state_slug = (kw.get('state') or '').strip()
        city_slug = (kw.get('city') or '').strip()
        sector_slug = (kw.get('sector') or '').strip()
        cashea = str(kw.get('cashea') or '').lower() in ('1', 'true', 'on', 'yes')
        verified = str(kw.get('verified') or '').lower() in ('1', 'true', 'on', 'yes')

        domain = [
            ('is_mirepuestos_vendor', '=', True),
            ('lifecycle_status', 'in', ('active', 'to_confirm')),
        ]
        if state_slug:
            st = env['mirepuestos.venezuela.state'].sudo().search([('slug', '=', state_slug)], limit=1)
            if st:
                domain.append(('mp_state_id', '=', st.id))
        if city_slug:
            ct = env['mirepuestos.venezuela.city'].sudo().search([('slug', '=', city_slug)], limit=1)
            if ct:
                domain.append(('mp_city_id', '=', ct.id))
        if sector_slug:
            sec = env['mirepuestos.sector'].sudo().search([('slug', '=', sector_slug)], limit=1)
            if sec:
                domain.append(('sector_ids', 'in', [sec.id]))
        if cashea:
            domain.append(('accepts_cashea', '=', True))
        if verified:
            domain.append(('verification_status', 'in', ('basic_verified', 'premium_verified')))
        if q:
            domain.extend(['|', '|', ('name', 'ilike', q), ('rif', 'ilike', q), ('other_brands_text', 'ilike', q)])

        vendors = env['res.partner'].sudo().search(domain, order='verification_status desc, accepts_cashea desc, name asc')
        values = {
            **facets,
            'vendor_list': vendors,
            'q': q,
            'active_state': state_slug,
            'active_city': city_slug,
            'active_sector': sector_slug,
            'cashea': cashea,
            'verified': verified,
            'canonical_url': f"{base_url}/tiendas",
            'mp_meta_title': 'Tiendas de Repuestos Verificadas en Venezuela | Barquisimeto, Cabudare y Lara — mirepuestos.com',
            'mp_meta_description': 'Directorio de empresas y talleres de repuestos verificados por RIF, foto de fachada, Cashea y contacto directo por WhatsApp.',
            'mp_no_index': len(vendors) == 0,
            'digitalca_wa_url': self._get_digitalca_whatsapp_url(),
        }
        return request.render('mirepuestos_marketplace.portal_vendors_directory', values)

    @http.route('/tienda/<string:vendor_slug>', type='http', auth='public', website=True, sitemap=False)
    def vendor_profile(self, vendor_slug, **kw):
        Partner = request.env['res.partner'].sudo()
        vendor = Partner.search([
            ('is_mirepuestos_vendor', '=', True),
            ('vendor_slug', '=', vendor_slug),
        ], limit=1)
        if not vendor and vendor_slug.isdigit():
            vendor = Partner.search([
                ('is_mirepuestos_vendor', '=', True),
                ('id', '=', int(vendor_slug)),
            ], limit=1)
        if not vendor:
            raise request.not_found()

        base_url = self._base_url()
        parts = request.env['mirepuestos.part.spec'].sudo().search([
            ('vendor_id', '=', vendor.id),
            ('is_published', '=', True),
            ('lifecycle_status', 'in', ('active', 'to_confirm')),
        ], order='last_price_update desc, id desc')

        values = {
            'vendor': vendor,
            'parts': parts,
            'facade_urls': vendor.get_facade_image_urls(),
            'brands_list': vendor.get_all_brands_list(),
            'social_list': [ln.strip() for ln in (vendor.social_links or '').splitlines() if ln.strip()],
            'canonical_url': f"{base_url}/tienda/{vendor.vendor_slug or vendor.id}",
            'mp_meta_title': f"{vendor.name} — Tienda Verificada en {vendor.mp_city_id.name or 'Venezuela'} | mirepuestos.com",
            'mp_meta_description': (vendor.vendor_description or f"{vendor.name} (RIF: {vendor.rif or 'en verificación'}). {vendor.payment_methods or 'Contacto directo por WhatsApp.'}")[:160],
            'mp_json_ld': self._safe_json_ld(vendor.get_vendor_json_ld(base_url=base_url)),
            'mp_no_index': vendor.lifecycle_status == 'paused_commercial',
            'digitalca_wa_url': self._get_digitalca_whatsapp_url(),
        }
        return request.render('mirepuestos_marketplace.portal_vendor_profile', values)

    # ─── REGISTRO PÚBLICO DE TIENDAS / EMPRESAS ───────────────────────────────
    @http.route('/registrar-tienda', type='http', auth='public', website=True, methods=['GET', 'POST'], sitemap=True)
    def vendor_register(self, **post):
        env = request.env
        base_url = self._base_url()
        facets = self._get_common_facets()
        errors = []
        form_data = dict(post)

        if request.httprequest.method == 'POST':
            company_name = (post.get('name') or '').strip()
            raw_rif = (post.get('rif') or '').strip()
            norm_rif = normalize_rif(raw_rif)
            email = (post.get('email') or '').strip()
            whatsapp = (post.get('whatsapp_number') or '').strip()
            wa_digits = normalize_whatsapp(whatsapp)
            state_id = int(post.get('mp_state_id')) if (post.get('mp_state_id') or '').isdigit() else False
            city_id = int(post.get('mp_city_id')) if (post.get('mp_city_id') or '').isdigit() else False
            street = (post.get('street') or '').strip()
            business_hours = (post.get('business_hours') or '').strip()
            local_video_url = (post.get('local_video_url') or '').strip()
            vendor_description = (post.get('vendor_description') or '').strip()
            other_brands = (post.get('other_brands_text') or '').strip()
            social_links = (post.get('social_links') or '').strip()
            wants_odoo = bool(post.get('wants_odoo_digitalca'))

            sector_ids = [int(x) for x in request.httprequest.form.getlist('sector_ids') if str(x).isdigit()]
            brand_ids = [int(x) for x in request.httprequest.form.getlist('brand_ids') if str(x).isdigit()]
            payment_ids = [int(x) for x in request.httprequest.form.getlist('payment_method_ids') if str(x).isdigit()]
            cashea_method = env.ref('mirepuestos_marketplace.pay_cashea', raise_if_not_found=False)
            accepts_cashea = bool(post.get('accepts_cashea')) or bool(cashea_method and cashea_method.id in payment_ids)
            if accepts_cashea and cashea_method and cashea_method.id not in payment_ids:
                payment_ids.append(cashea_method.id)

            # Validaciones explícitas de 3 partes
            if not company_name or len(company_name) < 3:
                errors.append("Falta el nombre comercial de la empresa (dato vacío o muy corto). Escriba la razón social o nombre del local (mínimo 3 letras).")
            if not raw_rif or not RIF_REGEX.match(norm_rif):
                errors.append(f"El RIF ingresado ('{raw_rif or 'vacío'}') no cumple el formato venezolano válido. Escríbalo así: J-40856375-4 (letra V, E, J, G o P, guion, números, guion y dígito final).")
            elif env['res.partner'].sudo().search_count([('is_mirepuestos_vendor', '=', True), ('rif', '=', norm_rif)]):
                errors.append(f"Ya existe una empresa registrada en mirepuestos.com con el RIF {norm_rif}. Si es tu tienda y deseas actualizar tus datos, escríbenos por WhatsApp a Digitalca indicando ese RIF.")
            if not wa_digits or len(wa_digits) < 11:
                errors.append(f"El número de WhatsApp ('{whatsapp or 'vacío'}') está incompleto. Ingrese un teléfono venezolano válido con código de operadora (ejemplo: 04145551234 o +584145551234).")
            if not state_id or not city_id:
                errors.append("Debe seleccionar tanto el Estado como la Ciudad donde opera tu tienda física.")
            if not sector_ids:
                errors.append("Selecciona al menos un sector o tipo de repuesto que vende tu empresa (por ejemplo: Automotriz, Motos, Línea Blanca, Refrigeración).")
            if not payment_ids:
                errors.append("Marca al menos un método de pago aceptado (Cashea, Pago Móvil, Zelle, Binance, Efectivo USD, etc.).")

            # Procesar fotos de fachada
            uploaded_files = request.httprequest.files.getlist('facade_photos')
            valid_images = []
            for f in uploaded_files:
                if not f or not f.filename:
                    continue
                mime = (f.mimetype or '').lower()
                if mime not in ALLOWED_IMAGE_MIMES:
                    errors.append(f"El archivo '{f.filename}' no es una imagen válida ({mime or 'desconocido'}). Sube solo imágenes JPG, PNG o WebP.")
                    continue
                content = f.read()
                if len(content) > MAX_UPLOAD_BYTES:
                    errors.append(f"La imagen '{f.filename}' supera el máximo permitido de 5 MB. Comprímela e intenta de nuevo.")
                    continue
                if content:
                    valid_images.append((f.filename, mime, content))

            if not errors:
                partner_vals = {
                    'name': company_name,
                    'is_company': True,
                    'is_mirepuestos_vendor': True,
                    'rif': norm_rif,
                    'vat': norm_rif,
                    'email': email or False,
                    'phone': whatsapp,
                    'whatsapp_number': whatsapp,
                    'street': street or False,
                    'mp_state_id': state_id,
                    'mp_city_id': city_id,
                    'business_hours': business_hours or False,
                    'local_video_url': local_video_url or False,
                    'vendor_description': vendor_description or False,
                    'other_brands_text': other_brands or False,
                    'social_links': social_links or False,
                    'accepts_cashea': accepts_cashea,
                    'payment_method_ids': [(6, 0, payment_ids)],
                    'sector_ids': [(6, 0, sector_ids)],
                    'brand_ids': [(6, 0, brand_ids)],
                    'verification_status': 'pending',
                    'lifecycle_status': 'active',
                    'wants_odoo_digitalca': wants_odoo,
                }
                if valid_images:
                    partner_vals['image_1920'] = base64.b64encode(valid_images[0][2]).decode('ascii')

                vendor = env['res.partner'].sudo().create(partner_vals)

                att_ids = []
                Attachment = env['ir.attachment'].sudo()
                for fname, mime, raw_bytes in valid_images:
                    att = Attachment.create({
                        'name': fname,
                        'raw': raw_bytes,
                        'mimetype': mime,
                        'res_model': 'res.partner',
                        'res_id': vendor.id,
                        'public': True,
                    })
                    att_ids.append(att.id)
                if att_ids:
                    vendor.sudo().write({'facade_photo_ids': [(6, 0, att_ids)]})

                # Crear oportunidad CRM para verificación gratuita + embudo Odoo by Digitalca
                env['crm.lead'].sudo().create({
                    'name': f"Nueva Tienda por Verificar — {vendor.name} ({norm_rif})",
                    'partner_id': vendor.id,
                    'email_from': email or False,
                    'phone': whatsapp,
                    'type': 'opportunity',
                    'description': (
                        f"Registro recibido desde mirepuestos.com/registrar-tienda.\n"
                        f"Empresa: {vendor.name}\n"
                        f"RIF: {norm_rif}\n"
                        f"Ubicación: {vendor.mp_city_id.name}, {vendor.mp_state_id.name}\n"
                        f"Acepta Cashea: {'Sí' if accepts_cashea else 'No'}\n"
                        f"Métodos de pago: {vendor.payment_methods}\n"
                        f"Fotos fachada subidas: {len(att_ids)}\n"
                        f"Video local: {local_video_url or 'No incluido'}\n"
                        f"Interesado en Odoo by Digitalca: {'SÍ (PRIORIDAD B2B)' if wants_odoo else 'Por evaluar'}"
                    ),
                })

                return request.render('mirepuestos_marketplace.portal_vendor_register_success', {
                    'vendor': vendor,
                    'uploaded_count': len(att_ids),
                    'digitalca_wa_url': self._get_digitalca_whatsapp_url(
                        f"Hola Digitalca, acabo de registrar mi tienda {vendor.name} (RIF: {norm_rif}) en mirepuestos.com para completar la verificación gratuita."
                    ),
                    'canonical_url': f"{base_url}/registrar-tienda",
                    'mp_meta_title': 'Registro Recibido — mirepuestos.com',
                    'mp_no_index': True,
                })

        values = {
            **facets,
            'errors': errors,
            'form_data': form_data,
            'selected_sector_ids': [int(x) for x in request.httprequest.form.getlist('sector_ids') if str(x).isdigit()] if request.httprequest.method == 'POST' else [],
            'selected_brand_ids': [int(x) for x in request.httprequest.form.getlist('brand_ids') if str(x).isdigit()] if request.httprequest.method == 'POST' else [],
            'selected_payment_ids': [int(x) for x in request.httprequest.form.getlist('payment_method_ids') if str(x).isdigit()] if request.httprequest.method == 'POST' else [],
            'canonical_url': f"{base_url}/registrar-tienda",
            'mp_meta_title': 'Registra y Verifica tu Tienda Gratis | mirepuestos.com',
            'mp_meta_description': 'Publica tu empresa de repuestos o taller sin comisión en mirepuestos.com. Verificación gratuita por RIF, foto de fachada, Cashea y contacto directo por WhatsApp.',
            'mp_no_index': False,
            'digitalca_wa_url': self._get_digitalca_whatsapp_url(),
        }
        return request.render('mirepuestos_marketplace.portal_vendor_register', values)

    # ─── TRACKING DE CLICS WHATSAPP ───────────────────────────────────────────
    @http.route('/mirepuestos/wa/<int:part_id>', type='http', auth='public', website=True, sitemap=False)
    def track_whatsapp_part(self, part_id, **kw):
        part = request.env['mirepuestos.part.spec'].sudo().browse(part_id).exists()
        if not part or not part.vendor_id:
            return request.redirect('/repuestos')
        vendor = part.vendor_id
        request.env['mirepuestos.lead.click'].sudo().create({
            'part_spec_id': part.id,
            'vendor_id': vendor.id,
            'source': 'web',
            'search_query': (kw.get('q') or '')[:200],
            'referrer': (request.httprequest.referrer or '')[:300],
            'user_agent': (request.httprequest.headers.get('User-Agent') or '')[:300],
            'ip_address': request.httprequest.remote_addr or '',
        })
        digits = normalize_whatsapp(vendor.whatsapp_number or vendor.phone)
        if not digits:
            return request.redirect(f"/tienda/{vendor.vendor_slug or vendor.id}")
        msg = urllib.parse.quote(part.get_whatsapp_message())
        return request.redirect(f"https://wa.me/{digits}?text={msg}", local=False)

    @http.route('/mirepuestos/wa/vendor/<int:vendor_id>', type='http', auth='public', website=True, sitemap=False)
    def track_whatsapp_vendor(self, vendor_id, **kw):
        vendor = request.env['res.partner'].sudo().browse(vendor_id).exists()
        if not vendor or not vendor.is_mirepuestos_vendor:
            return request.redirect('/tiendas')
        request.env['mirepuestos.lead.click'].sudo().create({
            'vendor_id': vendor.id,
            'source': 'vendor_profile',
            'referrer': (request.httprequest.referrer or '')[:300],
            'user_agent': (request.httprequest.headers.get('User-Agent') or '')[:300],
            'ip_address': request.httprequest.remote_addr or '',
        })
        digits = normalize_whatsapp(vendor.whatsapp_number or vendor.phone)
        if not digits:
            return request.redirect(f"/tienda/{vendor.vendor_slug or vendor.id}")
        msg = urllib.parse.quote(f"Hola {vendor.name}, encontré su tienda verificada en mirepuestos.com. Quisiera consultar disponibilidad de repuestos.")
        return request.redirect(f"https://wa.me/{digits}?text={msg}", local=False)

    # ─── PWA MANIFEST ─────────────────────────────────────────────────────────
    @http.route('/manifest.webmanifest', type='http', auth='public', website=False, sitemap=False)
    def pwa_manifest(self):
        manifest = {
            "name": "mirepuestos.com — Repuestos Verificados en Venezuela",
            "short_name": "mirepuestos",
            "description": "Como Mercado Libre, pero sin cobrar comisión; como Facebook Marketplace, pero solo de empresas verificadas.",
            "start_url": "/",
            "display": "standalone",
            "background_color": "#ffffff",
            "theme_color": "#0b3d91",
            "lang": "es-VE",
            "icons": [
                {
                    "src": "/mirepuestos_marketplace/static/description/icon.png",
                    "sizes": "128x128",
                    "type": "image/png",
                }
            ],
        }
        return request.make_response(
            json.dumps(manifest, ensure_ascii=False),
            headers=[('Content-Type', 'application/manifest+json; charset=utf-8')],
        )

    # ─── SITEMAPS XML SEGMENTADOS ─────────────────────────────────────────────
    def _xml_urlset(self, entries):
        lines = ['<?xml version="1.0" encoding="UTF-8"?>', '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
        for loc, lastmod in entries:
            lines.append('<url>')
            lines.append(f'<loc>{xml_escape(loc)}</loc>')
            if lastmod:
                lines.append(f'<lastmod>{xml_escape(lastmod)}</lastmod>')
            lines.append('</url>')
        lines.append('</urlset>')
        return request.make_response('\n'.join(lines), headers=[('Content-Type', 'application/xml; charset=utf-8')])

    @http.route('/mirepuestos-sitemap.xml', type='http', auth='public', website=True, sitemap=False)
    def sitemap_index(self):
        base = self._base_url()
        sitemaps = [
            f"{base}/sitemap-categorias.xml",
            f"{base}/sitemap-tiendas.xml",
            f"{base}/sitemap-repuestos.xml",
        ]
        lines = ['<?xml version="1.0" encoding="UTF-8"?>', '<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
        for sm in sitemaps:
            lines.append(f'<sitemap><loc>{xml_escape(sm)}</loc></sitemap>')
        lines.append('</sitemapindex>')
        return request.make_response('\n'.join(lines), headers=[('Content-Type', 'application/xml; charset=utf-8')])

    @http.route('/sitemap-repuestos.xml', type='http', auth='public', website=True, sitemap=False)
    def sitemap_parts(self):
        base = self._base_url()
        parts = request.env['mirepuestos.part.spec'].sudo().search([
            ('is_indexable', '=', True),
            ('slug', '!=', False),
        ], order='last_price_update desc', limit=5000)
        entries = []
        for p in parts:
            lm = (p.last_price_update or p.write_date).strftime('%Y-%m-%d') if (p.last_price_update or p.write_date) else ''
            entries.append((f"{base}/repuesto/{p.slug}", lm))
        return self._xml_urlset(entries)

    @http.route('/sitemap-tiendas.xml', type='http', auth='public', website=True, sitemap=False)
    def sitemap_vendors(self):
        base = self._base_url()
        vendors = request.env['res.partner'].sudo().search([
            ('is_mirepuestos_vendor', '=', True),
            ('is_indexable', '=', True),
            ('vendor_slug', '!=', False),
        ], limit=5000)
        entries = []
        for v in vendors:
            lm = v.write_date.strftime('%Y-%m-%d') if v.write_date else ''
            entries.append((f"{base}/tienda/{v.vendor_slug}", lm))
        return self._xml_urlset(entries)

    @http.route('/sitemap-categorias.xml', type='http', auth='public', website=True, sitemap=False)
    def sitemap_categories(self):
        base = self._base_url()
        entries = [
            (f"{base}/", ''),
            (f"{base}/repuestos", ''),
            (f"{base}/tiendas", ''),
            (f"{base}/registrar-tienda", ''),
        ]
        for s in request.env['mirepuestos.sector'].sudo().search([('active', '=', True)]):
            entries.append((f"{base}/repuestos/sector/{s.slug}", ''))
        for st in request.env['mirepuestos.venezuela.state'].sudo().search([('active', '=', True)]):
            entries.append((f"{base}/repuestos/estado/{st.slug}", ''))
            for ct in st.city_ids.filtered('active'):
                entries.append((f"{base}/repuestos/estado/{st.slug}/{ct.slug}", ''))
        for b in request.env['mirepuestos.part.brand'].sudo().search([('active', '=', True)]):
            entries.append((f"{base}/repuestos/marca/{b.slug}", ''))
        return self._xml_urlset(entries)
