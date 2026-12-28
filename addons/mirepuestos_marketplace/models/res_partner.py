# -*- coding: utf-8 -*-
import json
import re
from odoo import api, fields, models, _
from odoo.exceptions import ValidationError
from .mirepuestos_catalog import slugify_text


RIF_REGEX = re.compile(r'^[VEJGP]-\d{7,9}-\d$')


def normalize_rif(raw_rif):
    """Normaliza RIF venezolano a formato X-XXXXXXXX-X."""
    if not raw_rif:
        return ''
    clean = re.sub(r'[^VEJGP0-9]', '', raw_rif.upper())
    if len(clean) >= 9 and clean[0] in 'VEJGP' and clean[1:].isdigit():
        body = clean[1:-1]
        check = clean[-1]
        return f"{clean[0]}-{body}-{check}"
    return raw_rif.strip().upper()


def normalize_whatsapp(raw_phone):
    """Limpia un número de WhatsApp a solo dígitos internacionales (58...)."""
    digits = re.sub(r'\D', '', raw_phone or '')
    if not digits:
        return ''
    if digits.startswith('0') and len(digits) == 11:
        digits = '58' + digits[1:]
    elif len(digits) == 10 and digits[0] in ('4', '2'):
        digits = '58' + digits
    return digits


class ResPartner(models.Model):
    _inherit = 'res.partner'

    # ─── Identidad Comercial en mirepuestos.com ───────────────────────────────
    is_mirepuestos_vendor = fields.Boolean(string='Es Tienda MiRepuestos', default=False, index=True)
    vendor_slug = fields.Char(string='Slug Tienda URL', index=True)
    rif = fields.Char(string='RIF Venezolano', index=True, help='Ejemplo: J-40856375-4')
    facade_photo_ids = fields.Many2many(
        'ir.attachment',
        'mirepuestos_partner_facade_att_rel',
        'partner_id',
        'attachment_id',
        string='Fotos de Fachada / Local',
        help='Sube una o varias fotos reales de la fachada o mostrador de la tienda para generar confianza visual.',
    )
    local_video_url = fields.Char(
        string='Video Corto del Local (Opcional)',
        help='Enlace opcional a video corto del local (YouTube, Instagram Reel, TikTok o MP4).',
    )
    verification_status = fields.Selection([
        ('pending', 'Pendiente de Verificación'),
        ('basic_verified', 'Verificada (Básica)'),
        ('premium_verified', 'Verificada Premium'),
    ], string='Estado de Verificación', default='pending', tracking=True)

    # ─── Pagos, Sectores, Marcas y Ubicación ──────────────────────────────────
    accepts_cashea = fields.Boolean(string='Acepta Cashea', default=False, index=True)
    payment_method_ids = fields.Many2many(
        'mirepuestos.payment.method',
        'mirepuestos_partner_payment_rel',
        'partner_id',
        'method_id',
        string='Métodos de Pago Aceptados',
    )
    payment_methods = fields.Char(
        string='Resumen Métodos de Pago',
        compute='_compute_payment_methods_summary',
        store=True,
    )
    sector_ids = fields.Many2many(
        'mirepuestos.sector',
        'mirepuestos_partner_sector_rel',
        'partner_id',
        'sector_id',
        string='Sectores / Tipos de Repuesto',
    )
    brand_ids = fields.Many2many(
        'mirepuestos.part.brand',
        'mirepuestos_partner_brand_rel',
        'partner_id',
        'brand_id',
        string='Marcas que Vende',
    )
    other_brands_text = fields.Char(
        string='Otras Marcas (Texto Libre)',
        help='Marcas adicionales separadas por coma que vende la tienda.',
    )
    mp_state_id = fields.Many2one('mirepuestos.venezuela.state', string='Estado (MiRepuestos)', index=True)
    mp_city_id = fields.Many2one('mirepuestos.venezuela.city', string='Ciudad (MiRepuestos)', index=True)
    mp_state_name = fields.Char(string='Estado (Texto)', related='mp_state_id.name', readonly=True)
    mp_city_name = fields.Char(string='Ciudad (Texto)', related='mp_city_id.name', readonly=True)

    # ─── Contacto Rápido y Estado Comercial ───────────────────────────────────
    whatsapp_number = fields.Char(string='WhatsApp de Ventas', help='Ejemplo: +58 414 555 1234')
    whatsapp_digits = fields.Char(string='WhatsApp Normalizado', compute='_compute_whatsapp_digits', store=True)
    social_links = fields.Text(
        string='Redes Sociales (Instagram, Facebook, TikTok)',
        help='Un enlace por línea o formato JSON.',
    )
    business_hours = fields.Char(string='Horario de Atención', help='Ej: Lun-Vie 8:00am - 5:30pm / Sáb 8:30am - 1:00pm')
    vendor_description = fields.Text(string='Descripción de la Tienda')
    odoo_synced = fields.Boolean(string='Sincronizado con Odoo by Digitalca', default=False)
    wants_odoo_digitalca = fields.Boolean(string='Interesado en Odoo by Digitalca', default=False)
    lifecycle_status = fields.Selection([
        ('active', 'Activa (Indexable)'),
        ('to_confirm', 'Por Confirmar (Indexable con aviso)'),
        ('paused_commercial', 'Pausada Comercial (noindex)'),
    ], string='Estado en Portal', default='active', index=True, tracking=True)
    is_indexable = fields.Boolean(
        string='Indexable en Google/IA',
        compute='_compute_vendor_indexable',
        store=True,
    )

    # ─── Checklist de Validación de Carga y Métricas ──────────────────────────
    onboarding_checklist_ok = fields.Boolean(
        string='Checklist Completo',
        compute='_compute_onboarding_checklist',
        store=True,
    )
    onboarding_missing_items = fields.Char(
        string='Faltantes de Verificación',
        compute='_compute_onboarding_checklist',
        store=True,
    )
    part_spec_ids = fields.One2many('mirepuestos.part.spec', 'vendor_id', string='Repuestos Publicados')
    part_spec_count = fields.Integer(string='Total Repuestos', compute='_compute_vendor_metrics')
    lead_click_count = fields.Integer(string='Clics WhatsApp', compute='_compute_vendor_metrics')

    # ─── Garantía DDL en recargas CI/CD (Regla 8) ─────────────────────────────
    _MIREPUESTOS_DDL = """
        ALTER TABLE res_partner
            ADD COLUMN IF NOT EXISTS is_mirepuestos_vendor BOOLEAN DEFAULT FALSE,
            ADD COLUMN IF NOT EXISTS vendor_slug VARCHAR,
            ADD COLUMN IF NOT EXISTS rif VARCHAR,
            ADD COLUMN IF NOT EXISTS local_video_url VARCHAR,
            ADD COLUMN IF NOT EXISTS verification_status VARCHAR DEFAULT 'pending',
            ADD COLUMN IF NOT EXISTS accepts_cashea BOOLEAN DEFAULT FALSE,
            ADD COLUMN IF NOT EXISTS payment_methods VARCHAR,
            ADD COLUMN IF NOT EXISTS mp_state_id INTEGER,
            ADD COLUMN IF NOT EXISTS mp_city_id INTEGER,
            ADD COLUMN IF NOT EXISTS whatsapp_number VARCHAR,
            ADD COLUMN IF NOT EXISTS whatsapp_digits VARCHAR,
            ADD COLUMN IF NOT EXISTS social_links TEXT,
            ADD COLUMN IF NOT EXISTS business_hours VARCHAR,
            ADD COLUMN IF NOT EXISTS vendor_description TEXT,
            ADD COLUMN IF NOT EXISTS odoo_synced BOOLEAN DEFAULT FALSE,
            ADD COLUMN IF NOT EXISTS wants_odoo_digitalca BOOLEAN DEFAULT FALSE,
            ADD COLUMN IF NOT EXISTS lifecycle_status VARCHAR DEFAULT 'active',
            ADD COLUMN IF NOT EXISTS is_indexable BOOLEAN DEFAULT TRUE,
            ADD COLUMN IF NOT EXISTS onboarding_checklist_ok BOOLEAN DEFAULT FALSE,
            ADD COLUMN IF NOT EXISTS onboarding_missing_items VARCHAR;
    """

    @api.model
    def _register_hook(self):
        super()._register_hook()
        try:
            self.env.cr.execute(self._MIREPUESTOS_DDL)
            self.env.cr.commit()
        except Exception:
            pass

    def _auto_init(self):
        try:
            self.env.cr.execute(self._MIREPUESTOS_DDL)
        except Exception:
            pass
        super()._auto_init()

    def init(self):
        super().init()
        try:
            self.env.cr.execute(self._MIREPUESTOS_DDL)
        except Exception:
            pass

    # ─── Cómputos y Validaciones ──────────────────────────────────────────────
    @api.depends('payment_method_ids.name', 'accepts_cashea')
    def _compute_payment_methods_summary(self):
        for rec in self:
            names = list(rec.payment_method_ids.mapped('name'))
            if rec.accepts_cashea and not any('cashea' in n.lower() for n in names):
                names.insert(0, 'Cashea')
            rec.payment_methods = ', '.join(names) if names else ''

    @api.depends('whatsapp_number', 'phone')
    def _compute_whatsapp_digits(self):
        for rec in self:
            rec.whatsapp_digits = normalize_whatsapp(rec.whatsapp_number or rec.phone)

    @api.depends('lifecycle_status', 'is_mirepuestos_vendor')
    def _compute_vendor_indexable(self):
        for rec in self:
            rec.is_indexable = bool(
                rec.is_mirepuestos_vendor and rec.lifecycle_status in ('active', 'to_confirm')
            )

    @api.depends('rif', 'facade_photo_ids', 'image_1920', 'whatsapp_number', 'phone',
                 'payment_method_ids', 'accepts_cashea', 'sector_ids', 'mp_state_id', 'mp_city_id')
    def _compute_onboarding_checklist(self):
        for rec in self:
            missing = []
            if not rec.rif:
                missing.append('RIF venezolano')
            if not rec.facade_photo_ids and not rec.image_1920:
                missing.append('Foto real de fachada/local')
            if not (rec.whatsapp_number or rec.phone):
                missing.append('Número de WhatsApp')
            if not rec.payment_method_ids and not rec.accepts_cashea:
                missing.append('Al menos 1 método de pago')
            if not rec.sector_ids:
                missing.append('Al menos 1 sector/tipo de repuesto')
            if not rec.mp_state_id or not rec.mp_city_id:
                missing.append('Estado y ciudad')
            rec.onboarding_missing_items = ', '.join(missing)
            rec.onboarding_checklist_ok = len(missing) == 0

    def _compute_vendor_metrics(self):
        PartSpec = self.env['mirepuestos.part.spec'].sudo()
        LeadClick = self.env['mirepuestos.lead.click'].sudo()
        for rec in self:
            rec.part_spec_count = PartSpec.search_count([('vendor_id', '=', rec.id)])
            rec.lead_click_count = LeadClick.search_count([('vendor_id', '=', rec.id)])

    @api.constrains('rif', 'is_mirepuestos_vendor')
    def _check_rif_format_and_unique(self):
        for rec in self:
            if not rec.rif:
                continue
            norm = normalize_rif(rec.rif)
            if not RIF_REGEX.match(norm):
                raise ValidationError(
                    _("No se puede guardar la tienda porque el formato del RIF venezolano no es válido.\n\n"
                      "• Dato en conflicto: Tienda '%s', RIF ingresado '%s'.\n\n"
                      "• Cómo solucionarlo:\n"
                      "  1. Escriba el RIF con letra inicial (J, V, E, G o P), guion, entre 7 y 9 dígitos, guion y dígito verificador.\n"
                      "  2. Ejemplo válido: J-40856375-4.")
                    % (rec.name or 'Sin nombre', rec.rif)
                )
            if rec.is_mirepuestos_vendor:
                dup = self.sudo().search([
                    ('id', '!=', rec.id),
                    ('is_mirepuestos_vendor', '=', True),
                    ('rif', '=', norm),
                ], limit=1)
                if dup:
                    raise ValidationError(
                        _("No se puede registrar la tienda porque ya existe otra empresa registrada con ese mismo RIF.\n\n"
                          "• Registro en conflicto: '%s' (RIF: %s, Ciudad: %s, Estado: %s).\n\n"
                          "• Cómo solucionarlo:\n"
                          "  1. Verifique si su empresa ya aparece en el directorio /tiendas.\n"
                          "  2. Si desea actualizar datos o reclamar la ficha, escriba a Digitalca por WhatsApp indicando el RIF %s.")
                        % (dup.name, dup.rif, dup.mp_city_id.name or 'N/D', dup.verification_status, norm)
                    )

    @api.model_create_multi
    def create(self, vals_list):
        cashea_method = self.env.ref('mirepuestos_marketplace.pay_cashea', raise_if_not_found=False)
        for vals in vals_list:
            if vals.get('rif'):
                vals['rif'] = normalize_rif(vals['rif'])
                if not vals.get('vat'):
                    vals['vat'] = vals['rif']
            if vals.get('is_mirepuestos_vendor') and not vals.get('vendor_slug'):
                base_slug = slugify_text(vals.get('name') or 'tienda')
                vals['vendor_slug'] = self._unique_vendor_slug(base_slug)
            if cashea_method and vals.get('accepts_cashea') and not vals.get('payment_method_ids'):
                vals['payment_method_ids'] = [(4, cashea_method.id)]
        return super().create(vals_list)

    def write(self, vals):
        if vals.get('rif'):
            vals['rif'] = normalize_rif(vals['rif'])
            if 'vat' not in vals:
                vals['vat'] = vals['rif']
        res = super().write(vals)
        if 'name' in vals or 'is_mirepuestos_vendor' in vals:
            for rec in self:
                if rec.is_mirepuestos_vendor and not rec.vendor_slug:
                    super(ResPartner, rec).write({'vendor_slug': rec._unique_vendor_slug(slugify_text(rec.name), exclude_id=rec.id)})
        if 'payment_method_ids' in vals or 'accepts_cashea' in vals:
            cashea_method = self.env.ref('mirepuestos_marketplace.pay_cashea', raise_if_not_found=False)
            if cashea_method:
                for rec in self:
                    has_cashea = cashea_method in rec.payment_method_ids
                    if has_cashea and not rec.accepts_cashea:
                        super(ResPartner, rec).write({'accepts_cashea': True})
                    elif rec.accepts_cashea and not has_cashea and 'accepts_cashea' in vals:
                        super(ResPartner, rec).write({'payment_method_ids': [(4, cashea_method.id)]})
        return res

    def _unique_vendor_slug(self, base_slug, exclude_id=False):
        base = slugify_text(base_slug) or 'tienda'
        candidate = base
        idx = 2
        while True:
            dom = [('vendor_slug', '=', candidate)]
            if exclude_id:
                dom.append(('id', '!=', exclude_id))
            if not self.sudo().search_count(dom):
                return candidate
            candidate = f"{base}-{idx}"
            idx += 1

    # ─── Helpers de Portal / SEO / JSON-LD ────────────────────────────────────
    def get_facade_image_urls(self, base_url=''):
        self.ensure_one()
        prefix = (base_url or '').rstrip('/')
        urls = []
        for att in self.facade_photo_ids.sudo():
            urls.append(f"{prefix}/web/image/{att.id}")
        if not urls and self.image_1920:
            urls.append(f"{prefix}/web/image/res.partner/{self.id}/image_1920")
        return urls

    def get_all_brands_list(self):
        self.ensure_one()
        brands = list(self.brand_ids.mapped('name'))
        if self.other_brands_text:
            for item in self.other_brands_text.split(','):
                clean = item.strip()
                if clean and clean not in brands:
                    brands.append(clean)
        return brands

    def get_vendor_json_ld(self, base_url=''):
        self.ensure_one()
        prefix = (base_url or '').rstrip('/')
        url = f"{prefix}/tienda/{self.vendor_slug or self.id}"
        images = self.get_facade_image_urls(base_url=prefix)
        data = {
            "@context": "https://schema.org",
            "@type": ["LocalBusiness", "Store"],
            "name": self.name,
            "url": url,
            "taxID": self.rif or self.vat or '',
            "telephone": self.whatsapp_number or self.phone or '',
            "areaServed": {
                "@type": "Country",
                "name": "Venezuela",
            },
            "address": {
                "@type": "PostalAddress",
                "streetAddress": self.street or '',
                "addressLocality": self.mp_city_id.name or self.city or '',
                "addressRegion": self.mp_state_id.name or '',
                "addressCountry": "VE",
            },
        }
        if images:
            data["image"] = images
        if self.payment_methods:
            data["paymentAccepted"] = self.payment_methods
        if self.business_hours:
            data["openingHours"] = self.business_hours
        if self.vendor_description:
            data["description"] = self.vendor_description
        if self.social_links:
            same_as = [ln.strip() for ln in self.social_links.splitlines() if ln.strip().startswith('http')]
            if same_as:
                data["sameAs"] = same_as
        return json.dumps(data, ensure_ascii=False)

    # ─── Acciones de Verificación y Smart Buttons ─────────────────────────────
    def action_mark_basic_verified(self):
        for rec in self:
            if not rec.onboarding_checklist_ok:
                raise ValidationError(
                    _("No se puede aprobar la verificación porque faltan requisitos obligatorios de la tienda.\n\n"
                      "• Tienda: %s (RIF: %s)\n"
                      "• Requisitos faltantes: %s\n\n"
                      "• Cómo solucionarlo:\n"
                      "  1. Complete los datos faltantes indicados arriba en la pestaña 'MiRepuestos'.\n"
                      "  2. Vuelva a pulsar 'Aprobar Verificación Básica'.")
                    % (rec.name, rec.rif or 'Sin RIF', rec.onboarding_missing_items)
                )
            rec.write({'verification_status': 'basic_verified', 'lifecycle_status': 'active'})

    def action_mark_premium_verified(self):
        for rec in self:
            rec.action_mark_basic_verified()
            rec.write({'verification_status': 'premium_verified'})

    def action_view_vendor_parts(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Repuestos de %s') % self.name,
            'res_model': 'mirepuestos.part.spec',
            'view_mode': 'list,form',
            'domain': [('vendor_id', '=', self.id)],
            'context': {'default_vendor_id': self.id},
        }

    def action_view_vendor_leads(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Clics WhatsApp de %s') % self.name,
            'res_model': 'mirepuestos.lead.click',
            'view_mode': 'list,form,pivot,graph',
            'domain': [('vendor_id', '=', self.id)],
            'context': {'default_vendor_id': self.id},
        }
