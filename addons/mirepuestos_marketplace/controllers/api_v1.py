# -*- coding: utf-8 -*-
import json
import urllib.parse
from odoo import http
from odoo.http import request
from odoo.addons.mirepuestos_marketplace.models.part_spec import (
    CONDITION_SELECTION,
    SECTOR_SELECTION,
    STOCK_STATUS_SELECTION,
    normalize_part_number,
)
from odoo.addons.mirepuestos_marketplace.models.res_partner import normalize_whatsapp


CORS_HEADERS = [
    ('Access-Control-Allow-Origin', '*'),
    ('Access-Control-Allow-Methods', 'GET, POST, OPTIONS'),
    ('Access-Control-Allow-Headers', 'Content-Type, Authorization'),
]


def _json_resp(payload, status=200):
    return request.make_json_response(payload, headers=CORS_HEADERS, status=status)


class MirepuestosApiV1Controller(http.Controller):
    """Contrato REST JSON v1 para Fase 2 (App Móvil exclusiva de compradores)."""

    def _serialize_vendor(self, v, base_url='', include_parts=False):
        data = {
            'id': v.id,
            'slug': v.vendor_slug or str(v.id),
            'name': v.name,
            'rif': v.rif or '',
            'verification_status': v.verification_status,
            'lifecycle_status': v.lifecycle_status,
            'accepts_cashea': bool(v.accepts_cashea),
            'payment_methods': v.payment_method_ids.mapped('code'),
            'payment_methods_labels': v.payment_method_ids.mapped('name'),
            'sectors': v.sector_ids.mapped('code'),
            'brands': v.get_all_brands_list(),
            'state': v.mp_state_id.name if v.mp_state_id else '',
            'state_slug': v.mp_state_id.slug if v.mp_state_id else '',
            'city': v.mp_city_id.name if v.mp_city_id else '',
            'city_slug': v.mp_city_id.slug if v.mp_city_id else '',
            'address': v.street or '',
            'business_hours': v.business_hours or '',
            'whatsapp_digits': normalize_whatsapp(v.whatsapp_number or v.phone),
            'local_video_url': v.local_video_url or '',
            'facade_images': v.get_facade_image_urls(base_url=base_url),
            'odoo_synced': bool(v.odoo_synced),
            'url': f"{base_url}/tienda/{v.vendor_slug or v.id}",
        }
        if include_parts:
            parts = request.env['mirepuestos.part.spec'].sudo().search([
                ('vendor_id', '=', v.id),
                ('is_published', '=', True),
                ('lifecycle_status', 'in', ('active', 'to_confirm')),
            ], limit=100)
            data['parts'] = [self._serialize_part(p, base_url=base_url) for p in parts]
        return data

    def _serialize_part(self, p, base_url='', detail=False):
        digits = normalize_whatsapp(p.vendor_id.whatsapp_number or p.vendor_id.phone)
        wa_url = (
            f"https://wa.me/{digits}?text={urllib.parse.quote(p.get_whatsapp_message())}"
            if digits else ''
        )
        data = {
            'id': p.id,
            'slug': p.slug or str(p.id),
            'name': p.name,
            'sector': p.sector,
            'oem_part_number': p.oem_part_number or '',
            'part_number_normalized': p.part_number_normalized or '',
            'cross_references': p.get_cross_refs_list(),
            'brand': p.part_brand_id.name if p.part_brand_id else '',
            'brand_slug': p.part_brand_id.slug if p.part_brand_id else '',
            'condition': p.condition,
            'stock_status': p.stock_status,
            'lifecycle_status': p.lifecycle_status,
            'is_indexable': bool(p.is_indexable),
            'price_usd_ref': p.price_usd_ref,
            'price_ves_ref': p.price_ves_ref,
            'rate_source': p.rate_source,
            'bcv_rate_used': p.bcv_rate_used,
            'last_price_update': p.last_price_update.isoformat() if p.last_price_update else None,
            'compatible_makes': p.compatible_makes or '',
            'compatible_models': p.compatible_models or '',
            'year_from': p.year_from or None,
            'year_to': p.year_to or None,
            'engine_or_chassis': p.engine_or_chassis or '',
            'image_url': f"{base_url}/web/image/mirepuestos.part.spec/{p.id}/image_1920" if p.image_1920 else None,
            'vendor': {
                'id': p.vendor_id.id,
                'slug': p.vendor_id.vendor_slug or str(p.vendor_id.id),
                'name': p.vendor_id.name,
                'rif': p.vendor_id.rif or '',
                'verification_status': p.vendor_id.verification_status,
                'accepts_cashea': bool(p.vendor_id.accepts_cashea),
                'state': p.vendor_id.mp_state_id.name if p.vendor_id.mp_state_id else '',
                'city': p.vendor_id.mp_city_id.name if p.vendor_id.mp_city_id else '',
            },
            'whatsapp_url': wa_url,
            'url': f"{base_url}/repuesto/{p.slug or p.id}",
        }
        if detail:
            data['attributes'] = {
                'diameter_mm': p.diameter_mm or None,
                'diameter_in': p.diameter_in or None,
                'length_mm': p.length_mm or None,
                'thread_spec': p.thread_spec or '',
                'voltage_v': p.voltage_v or None,
                'frequency_hz': p.frequency_hz or None,
                'btu_capacity': p.btu_capacity or None,
                'refrigerant_type': p.refrigerant_type or '',
                'capacity_liters_kg': p.capacity_liters_kg or None,
                'material': p.material or '',
            }
            data['geo_summary'] = p.geo_summary_text or ''
        return data

    def _base_url(self):
        return request.httprequest.url_root.rstrip('/')

    @http.route('/api/v1/mirepuestos/facets', type='http', auth='public', methods=['GET'], csrf=False, sitemap=False)
    def api_facets(self, **kw):
        env = request.env
        return _json_resp({
            'sectors': [{'code': s.code, 'slug': s.slug, 'name': s.name} for s in env['mirepuestos.sector'].sudo().search([('active', '=', True)])],
            'states': [
                {
                    'slug': st.slug,
                    'name': st.name,
                    'is_priority': bool(st.is_priority),
                    'cities': [{'slug': c.slug, 'name': c.name} for c in st.city_ids.filtered('active')],
                }
                for st in env['mirepuestos.venezuela.state'].sudo().search([('active', '=', True)])
            ],
            'brands': [{'slug': b.slug, 'name': b.name} for b in env['mirepuestos.part.brand'].sudo().search([('active', '=', True)])],
            'payment_methods': [{'code': m.code, 'name': m.name, 'is_installment': bool(m.is_installment)} for m in env['mirepuestos.payment.method'].sudo().search([('active', '=', True)])],
            'conditions': [{'code': k, 'label': v} for k, v in CONDITION_SELECTION],
            'stock_statuses': [{'code': k, 'label': v} for k, v in STOCK_STATUS_SELECTION],
            'bcv_rate_ves': env['mirepuestos.part.spec'].sudo()._get_effective_ves_rate(),
        })

    @http.route('/api/v1/mirepuestos/catalog', type='http', auth='public', methods=['GET'], csrf=False, sitemap=False)
    def api_catalog(self, **kw):
        env = request.env
        base_url = self._base_url()
        q = (kw.get('q') or '').strip()
        sector = (kw.get('sector') or '').strip()
        state = (kw.get('state') or '').strip()
        city = (kw.get('city') or '').strip()
        brand = (kw.get('brand') or '').strip()
        cashea = str(kw.get('cashea') or '').lower() in ('1', 'true', 'yes')
        verified = str(kw.get('verified') or '').lower() in ('1', 'true', 'yes')
        try:
            page = max(1, int(kw.get('page', 1)))
            limit = min(50, max(1, int(kw.get('limit', 20))))
        except (TypeError, ValueError):
            page, limit = 1, 20

        domain = [
            ('is_published', '=', True),
            ('lifecycle_status', 'in', ('active', 'to_confirm')),
            ('vendor_id.lifecycle_status', 'in', ('active', 'to_confirm')),
        ]
        if sector:
            domain.append(('sector', '=', sector))
        if state:
            domain.append(('vendor_state_id.slug', '=', state))
        if city:
            domain.append(('vendor_city_id.slug', '=', city))
        if brand:
            domain.append(('part_brand_id.slug', '=', brand))
        if cashea:
            domain.append(('vendor_accepts_cashea', '=', True))
        if verified:
            domain.append(('vendor_verification_status', 'in', ('basic_verified', 'premium_verified')))
        if q:
            q_norm = normalize_part_number(q)
            or_terms = [
                ('name', 'ilike', q),
                ('oem_part_number', 'ilike', q),
                ('cross_references', 'ilike', q),
                ('compatible_models', 'ilike', q),
            ]
            if q_norm:
                or_terms.append(('part_number_normalized', 'ilike', q_norm))
                or_terms.append(('cross_references_normalized', 'ilike', q_norm))
            domain.extend(['|'] * (len(or_terms) - 1))
            domain.extend(or_terms)

        PartSpec = env['mirepuestos.part.spec'].sudo()
        total = PartSpec.search_count(domain)
        parts = PartSpec.search(domain, order='last_price_update desc, id desc', limit=limit, offset=(page - 1) * limit)
        return _json_resp({
            'total': total,
            'page': page,
            'limit': limit,
            'items': [self._serialize_part(p, base_url=base_url) for p in parts],
        })

    @http.route('/api/v1/mirepuestos/parts/<string:slug>', type='http', auth='public', methods=['GET'], csrf=False, sitemap=False)
    def api_part_detail(self, slug, **kw):
        PartSpec = request.env['mirepuestos.part.spec'].sudo()
        part = PartSpec.search([('slug', '=', slug), ('is_published', '=', True)], limit=1)
        if not part and slug.isdigit():
            part = PartSpec.search([('id', '=', int(slug)), ('is_published', '=', True)], limit=1)
        if not part:
            return _json_resp({'error': 'Repuesto no encontrado'}, status=404)
        return _json_resp(self._serialize_part(part, base_url=self._base_url(), detail=True))

    @http.route('/api/v1/mirepuestos/vendors', type='http', auth='public', methods=['GET'], csrf=False, sitemap=False)
    def api_vendors(self, **kw):
        domain = [
            ('is_mirepuestos_vendor', '=', True),
            ('lifecycle_status', 'in', ('active', 'to_confirm')),
        ]
        if kw.get('state'):
            domain.append(('mp_state_id.slug', '=', kw['state']))
        if kw.get('city'):
            domain.append(('mp_city_id.slug', '=', kw['city']))
        if str(kw.get('cashea') or '').lower() in ('1', 'true', 'yes'):
            domain.append(('accepts_cashea', '=', True))
        vendors = request.env['res.partner'].sudo().search(domain, order='verification_status desc, name asc', limit=100)
        base_url = self._base_url()
        return _json_resp({
            'total': len(vendors),
            'items': [self._serialize_vendor(v, base_url=base_url) for v in vendors],
        })

    @http.route('/api/v1/mirepuestos/vendors/<string:slug>', type='http', auth='public', methods=['GET'], csrf=False, sitemap=False)
    def api_vendor_detail(self, slug, **kw):
        Partner = request.env['res.partner'].sudo()
        v = Partner.search([('is_mirepuestos_vendor', '=', True), ('vendor_slug', '=', slug)], limit=1)
        if not v and slug.isdigit():
            v = Partner.search([('is_mirepuestos_vendor', '=', True), ('id', '=', int(slug))], limit=1)
        if not v:
            return _json_resp({'error': 'Tienda no encontrada'}, status=404)
        return _json_resp(self._serialize_vendor(v, base_url=self._base_url(), include_parts=True))

    @http.route('/api/v1/mirepuestos/leads/click', type='http', auth='public', methods=['POST', 'OPTIONS'], csrf=False, sitemap=False)
    def api_track_lead_click(self, **kw):
        if request.httprequest.method == 'OPTIONS':
            return _json_resp({'ok': True})
        try:
            body = json.loads(request.httprequest.get_data(as_text=True) or '{}')
        except json.JSONDecodeError:
            return _json_resp({'error': 'JSON inválido'}, status=400)

        vendor_id = body.get('vendor_id')
        part_id = body.get('part_spec_id')
        if not vendor_id:
            return _json_resp({'error': 'vendor_id es obligatorio'}, status=400)

        vendor = request.env['res.partner'].sudo().browse(int(vendor_id)).exists()
        if not vendor or not vendor.is_mirepuestos_vendor:
            return _json_resp({'error': 'Tienda no válida'}, status=404)

        part = request.env['mirepuestos.part.spec'].sudo().browse(int(part_id)).exists() if part_id else False
        click = request.env['mirepuestos.lead.click'].sudo().create({
            'vendor_id': vendor.id,
            'part_spec_id': part.id if part else False,
            'source': 'mobile_app',
            'search_query': (body.get('search_query') or '')[:200],
            'user_agent': (request.httprequest.headers.get('User-Agent') or '')[:300],
            'ip_address': request.httprequest.remote_addr or '',
        })
        digits = normalize_whatsapp(vendor.whatsapp_number or vendor.phone)
        msg = part.get_whatsapp_message() if part else f"Hola {vendor.name}, te contacto desde la app de mirepuestos.com."
        wa_url = f"https://wa.me/{digits}?text={urllib.parse.quote(msg)}" if digits else ''
        return _json_resp({'ok': True, 'lead_id': click.id, 'whatsapp_url': wa_url}, status=201)
