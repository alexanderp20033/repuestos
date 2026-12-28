# -*- coding: utf-8 -*-
import json
import re
from datetime import timedelta
from odoo import api, fields, models, _
from odoo.exceptions import ValidationError
from .mirepuestos_catalog import slugify_text


def normalize_part_number(raw_code):
    """Normaliza código OEM o referencia cruzada: mayúsculas, sin espacios ni símbolos."""
    return re.sub(r'[^A-Z0-9]', '', (raw_code or '').upper())


def normalize_cross_references(raw_refs):
    """Devuelve todas las referencias cruzadas normalizadas separadas por espacio."""
    if not raw_refs:
        return ''
    tokens = re.split(r'[,;\n/]+', raw_refs)
    normalized = []
    for tok in tokens:
        norm = normalize_part_number(tok)
        if norm and norm not in normalized:
            normalized.append(norm)
    return ' '.join(normalized)


SECTOR_SELECTION = [
    ('automotive', 'Automotriz'),
    ('motos', 'Motos'),
    ('refrigeration', 'Refrigeración y A/A'),
    ('white_goods', 'Línea Blanca'),
    ('brown_goods', 'Línea Marrón'),
    ('agricultural', 'Agrícola y Maquinaria'),
    ('hardware_bearings', 'Ferretería y Rodamientos'),
    ('workshops', 'Talleres y Servicios'),
]

CONDITION_SELECTION = [
    ('new_oem', 'Nuevo Original (OEM)'),
    ('new_replacement', 'Nuevo Reemplazo / Genérico Certificado'),
    ('used_imported', 'Usado Importado'),
    ('refurbished', 'Reacondicionado / Reconstruido'),
]

STOCK_STATUS_SELECTION = [
    ('available_today', 'Disponible Hoy'),
    ('low_stock', 'Pocas Unidades'),
    ('confirm_whatsapp', 'Confirmar por WhatsApp'),
]

LIFECYCLE_SELECTION = [
    ('active', 'Activo (Indexable)'),
    ('to_confirm', 'Por Confirmar Frescura (Indexable con aviso)'),
    ('paused_commercial', 'Pausado Comercial (noindex)'),
]


class ProductTemplate(models.Model):
    _inherit = 'product.template'

    mirepuestos_spec_ids = fields.One2many(
        'mirepuestos.part.spec',
        'product_tmpl_id',
        string='Fichas Técnicas MiRepuestos',
    )
    mirepuestos_spec_count = fields.Integer(
        string='Publicaciones MiRepuestos',
        compute='_compute_mirepuestos_spec_count',
    )
    default_oem_part_number = fields.Char(string='Número de Parte OEM Principal', index=True)

    _MP_PRODUCT_DDL = """
        ALTER TABLE product_template
            ADD COLUMN IF NOT EXISTS default_oem_part_number VARCHAR;
    """

    @api.model
    def _register_hook(self):
        super()._register_hook()
        try:
            self.env.cr.execute(self._MP_PRODUCT_DDL)
            self.env.cr.commit()
        except Exception:
            pass

    def _auto_init(self):
        try:
            self.env.cr.execute(self._MP_PRODUCT_DDL)
        except Exception:
            pass
        super()._auto_init()

    def init(self):
        super().init()
        try:
            self.env.cr.execute(self._MP_PRODUCT_DDL)
        except Exception:
            pass

    def _compute_mirepuestos_spec_count(self):
        Spec = self.env['mirepuestos.part.spec'].sudo()
        for rec in self:
            rec.mirepuestos_spec_count = Spec.search_count([('product_tmpl_id', '=', rec.id)])

    def action_view_mirepuestos_specs(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Fichas MiRepuestos'),
            'res_model': 'mirepuestos.part.spec',
            'view_mode': 'list,form',
            'domain': [('product_tmpl_id', '=', self.id)],
            'context': {'default_product_tmpl_id': self.id, 'default_name': self.name},
        }


class MirepuestosPartSpec(models.Model):
    _name = 'mirepuestos.part.spec'
    _description = 'Ficha Técnica de Repuesto (mirepuestos.com)'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'last_price_update desc, id desc'

    # ─── Identificación y Publicación ─────────────────────────────────────────
    name = fields.Char(string='Título del Repuesto', required=True, index=True, tracking=True)
    slug = fields.Char(string='Slug URL Canónica', index=True, copy=False)
    product_tmpl_id = fields.Many2one('product.template', string='Producto Base Odoo', ondelete='set null')
    vendor_id = fields.Many2one(
        'res.partner',
        string='Tienda / Proveedor',
        required=True,
        domain=[('is_mirepuestos_vendor', '=', True)],
        index=True,
        tracking=True,
    )
    vendor_state_id = fields.Many2one(related='vendor_id.mp_state_id', string='Estado', store=True, index=True)
    vendor_city_id = fields.Many2one(related='vendor_id.mp_city_id', string='Ciudad', store=True, index=True)
    vendor_accepts_cashea = fields.Boolean(related='vendor_id.accepts_cashea', string='Acepta Cashea', store=True, index=True)
    vendor_verification_status = fields.Selection(related='vendor_id.verification_status', string='Verificación Tienda', store=True)

    is_published = fields.Boolean(string='Publicado en Portal', default=True, index=True)
    image_1920 = fields.Image(string='Foto Principal del Repuesto', max_width=1200, max_height=1200)
    short_summary = fields.Text(string='Resumen Comercial Corto')

    # ─── Identificadores Técnicos / OEM ───────────────────────────────────────
    oem_part_number = fields.Char(string='Número de Parte OEM', index=True, tracking=True)
    part_number_normalized = fields.Char(
        string='OEM Normalizado',
        compute='_compute_normalized_codes',
        store=True,
        index=True,
    )
    cross_references = fields.Text(
        string='Equivalencias / Referencias Cruzadas',
        help='Códigos equivalentes separados por coma o salto de línea (ej: 90915-YZZD3, W712/80, PH3614).',
    )
    cross_references_normalized = fields.Text(
        string='Equivalencias Normalizadas',
        compute='_compute_normalized_codes',
        store=True,
    )
    part_brand_id = fields.Many2one('mirepuestos.part.brand', string='Marca del Repuesto', index=True)
    condition = fields.Selection(CONDITION_SELECTION, string='Condición', default='new_oem', required=True, index=True)

    # ─── Compatibilidad ───────────────────────────────────────────────────────
    sector = fields.Selection(SECTOR_SELECTION, string='Sector / Rubro', required=True, index=True, default='automotive')
    compatible_makes = fields.Char(string='Marcas Compatibles', help='Ej: Toyota, Chevrolet, Ford')
    compatible_models = fields.Char(string='Modelos Compatibles', help='Ej: Corolla, Hilux, Aveo, Silverado')
    year_from = fields.Integer(string='Año Desde')
    year_to = fields.Integer(string='Año Hasta')
    engine_or_chassis = fields.Char(string='Motor / Chasis / Serie', help='Ej: 1ZZ-FE 1.8L, 2GR-FE, Inverter 12000 BTU')

    # ─── Atributos Técnicos Tipados ───────────────────────────────────────────
    diameter_mm = fields.Float(string='Diámetro (mm)', digits=(10, 2))
    diameter_in = fields.Float(string='Diámetro (pulgadas)', digits=(10, 3))
    length_mm = fields.Float(string='Longitud (mm)', digits=(10, 2))
    thread_spec = fields.Char(string='Especificación de Rosca', help='Ej: M12x1.25, 3/4-16 UNF')
    voltage_v = fields.Integer(string='Voltaje (V)', help='Ej: 12, 110, 220')
    frequency_hz = fields.Integer(string='Frecuencia (Hz)', help='Ej: 50, 60')
    btu_capacity = fields.Integer(string='Capacidad (BTU)', help='Ej: 9000, 12000, 18000, 24000')
    refrigerant_type = fields.Char(string='Tipo de Refrigerante', help='Ej: R134a, R410A, R22, R600a')
    capacity_liters_kg = fields.Float(string='Capacidad (Litros / Kg)', digits=(10, 2))
    material = fields.Char(string='Material', help='Ej: Acero cromado, Cerámica, Aluminio, NBR')

    # ─── Precios y Frescura ───────────────────────────────────────────────────
    price_usd_ref = fields.Float(string='Precio Referencial (USD)', digits=(12, 2), tracking=True)
    price_ves_ref = fields.Float(
        string='Precio Referencial (Bs)',
        digits=(14, 2),
        compute='_compute_price_ves_ref',
        inverse='_inverse_price_ves_ref',
        store=True,
    )
    price_ves_manual = fields.Boolean(string='Precio Bs Manual', default=False)
    rate_source = fields.Selection([
        ('bcv', 'Tasa Oficial BCV'),
        ('reference', 'Tasa Referencial'),
    ], string='Fuente de Tasa', default='bcv', required=True)
    bcv_rate_used = fields.Float(string='Tasa Aplicada (Bs/USD)', digits=(12, 4), compute='_compute_price_ves_ref', store=True)
    stock_status = fields.Selection(STOCK_STATUS_SELECTION, string='Disponibilidad', default='available_today', required=True, index=True)
    last_price_update = fields.Datetime(string='Última Actualización de Precio', default=fields.Datetime.now, index=True)
    lifecycle_status = fields.Selection(LIFECYCLE_SELECTION, string='Estado SEO / Frescura', default='active', required=True, index=True, tracking=True)
    is_indexable = fields.Boolean(string='Indexable (Google/IA)', compute='_compute_is_indexable', store=True)

    # ─── Métricas y GEO ───────────────────────────────────────────────────────
    lead_click_count = fields.Integer(string='Clics WhatsApp', compute='_compute_lead_click_count')
    geo_summary_text = fields.Text(string='Resumen Técnico Verificable (GEO)', compute='_compute_geo_summary')

    @api.depends('oem_part_number', 'cross_references')
    def _compute_normalized_codes(self):
        for rec in self:
            rec.part_number_normalized = normalize_part_number(rec.oem_part_number)
            rec.cross_references_normalized = normalize_cross_references(rec.cross_references)

    @api.depends('lifecycle_status', 'is_published', 'vendor_id.lifecycle_status')
    def _compute_is_indexable(self):
        for rec in self:
            vendor_ok = bool(rec.vendor_id and rec.vendor_id.lifecycle_status in ('active', 'to_confirm'))
            rec.is_indexable = bool(
                rec.is_published
                and vendor_ok
                and rec.lifecycle_status in ('active', 'to_confirm')
            )

    def _get_effective_ves_rate(self):
        """Obtiene la tasa USD->Bs desde res.currency.rate o parámetro configurable (cero hardcode)."""
        ICP = self.env['ir.config_parameter'].sudo()
        usd = self.env['res.currency'].sudo().search([('name', '=', 'USD')], limit=1)
        ves = self.env['res.currency'].sudo().search([('name', 'in', ('VES', 'VEF'))], limit=1)
        if usd and ves:
            rate_rec = self.env['res.currency.rate'].sudo().search([
                ('currency_id', '=', ves.id),
            ], order='name desc, id desc', limit=1)
            if rate_rec and rate_rec.rate > 0:
                return round(rate_rec.rate, 4)
        raw_param = ICP.get_param('mirepuestos.bcv_rate_ves', '65.00')
        try:
            rate_val = float(raw_param)
            if rate_val > 0:
                return round(rate_val, 4)
        except (TypeError, ValueError):
            pass
        return 65.0

    @api.depends('price_usd_ref', 'rate_source', 'price_ves_manual')
    def _compute_price_ves_ref(self):
        rate = self._get_effective_ves_rate()
        for rec in self:
            rec.bcv_rate_used = rate
            if not rec.price_ves_manual:
                rec.price_ves_ref = round((rec.price_usd_ref or 0.0) * rate, 2) if rec.price_usd_ref else 0.0

    def _inverse_price_ves_ref(self):
        for rec in self:
            rec.price_ves_manual = True

    def _compute_lead_click_count(self):
        LeadClick = self.env['mirepuestos.lead.click'].sudo()
        for rec in self:
            rec.lead_click_count = LeadClick.search_count([('part_spec_id', '=', rec.id)])

    @api.depends('name', 'oem_part_number', 'part_brand_id', 'condition', 'sector',
                 'compatible_makes', 'compatible_models', 'year_from', 'year_to',
                 'price_usd_ref', 'price_ves_ref', 'rate_source', 'stock_status',
                 'vendor_id', 'last_price_update')
    def _compute_geo_summary(self):
        cond_map = dict(CONDITION_SELECTION)
        sector_map = dict(SECTOR_SELECTION)
        stock_map = dict(STOCK_STATUS_SELECTION)
        rate_map = {'bcv': 'Tasa Oficial BCV', 'reference': 'Tasa Referencial'}
        for rec in self:
            parts = [
                f"{rec.name}.",
                f"Sector: {sector_map.get(rec.sector, rec.sector)}.",
                f"Condición: {cond_map.get(rec.condition, rec.condition)}.",
            ]
            if rec.part_brand_id:
                parts.append(f"Marca: {rec.part_brand_id.name}.")
            if rec.oem_part_number:
                parts.append(f"Número de parte OEM: {rec.oem_part_number}.")
            if rec.compatible_makes or rec.compatible_models:
                years = ''
                if rec.year_from and rec.year_to:
                    years = f" ({rec.year_from}-{rec.year_to})"
                elif rec.year_from:
                    years = f" (desde {rec.year_from})"
                compat = ' '.join(filter(None, [rec.compatible_makes, rec.compatible_models])) + years
                parts.append(f"Compatibilidad: {compat}.")
            if rec.price_usd_ref:
                parts.append(
                    f"Precio referencial: ${rec.price_usd_ref:,.2f} USD"
                    + (f" / Bs. {rec.price_ves_ref:,.2f} ({rate_map.get(rec.rate_source, '')})" if rec.price_ves_ref else "")
                    + "."
                )
            parts.append(f"Disponibilidad: {stock_map.get(rec.stock_status, rec.stock_status)}.")
            if rec.vendor_id:
                loc = ', '.join(filter(None, [rec.vendor_id.mp_city_id.name, rec.vendor_id.mp_state_id.name]))
                verif = 'empresa verificada' if rec.vendor_id.verification_status != 'pending' else 'en verificación'
                cashea = ' Acepta Cashea.' if rec.vendor_id.accepts_cashea else ''
                parts.append(f"Vendido por: {rec.vendor_id.name} ({verif}{', ' + loc if loc else ''}, RIF: {rec.vendor_id.rif or 'por validar'}).{cashea}")
            rec.geo_summary_text = ' '.join(parts)

    @api.constrains('price_usd_ref', 'year_from', 'year_to')
    def _check_values(self):
        for rec in self:
            if rec.price_usd_ref and rec.price_usd_ref < 0:
                raise ValidationError(
                    _("No se puede guardar el repuesto porque el precio referencial en USD es negativo.\n\n"
                      "• Dato en conflicto: '%s' con precio USD %.2f.\n\n"
                      "• Cómo solucionarlo:\n"
                      "  1. Ingrese un monto igual o mayor a 0.00 en 'Precio Referencial (USD)'.\n"
                      "  2. Vuelva a guardar.") % (rec.name, rec.price_usd_ref)
                )
            if rec.year_from and rec.year_to and rec.year_from > rec.year_to:
                raise ValidationError(
                    _("No se puede guardar el repuesto porque el rango de años de compatibilidad está invertido.\n\n"
                      "• Dato en conflicto: '%s' tiene Año Desde (%s) mayor que Año Hasta (%s).\n\n"
                      "• Cómo solucionarlo:\n"
                      "  1. Asegúrese de que 'Año Desde' sea menor o igual que 'Año Hasta'.\n"
                      "  2. Vuelva a guardar.") % (rec.name, rec.year_from, rec.year_to)
                )

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not vals.get('slug'):
                base = ' '.join(filter(None, [vals.get('name'), vals.get('oem_part_number')]))
                vals['slug'] = self._unique_part_slug(slugify_text(base))
            if vals.get('price_usd_ref') and not vals.get('last_price_update'):
                vals['last_price_update'] = fields.Datetime.now()
        return super().create(vals_list)

    def write(self, vals):
        if ('price_usd_ref' in vals or 'price_ves_ref' in vals) and 'last_price_update' not in vals:
            vals['last_price_update'] = fields.Datetime.now()
            if 'lifecycle_status' not in vals:
                # Si se actualiza el precio manualmente, reactiva automáticamente a 'active'
                for rec in self:
                    if rec.lifecycle_status == 'to_confirm':
                        super(MirepuestosPartSpec, rec).write({'lifecycle_status': 'active'})
        res = super().write(vals)
        return res

    def _unique_part_slug(self, base_slug, exclude_id=False):
        base = slugify_text(base_slug)[:90] or 'repuesto'
        candidate = base
        idx = 2
        while True:
            dom = [('slug', '=', candidate)]
            if exclude_id:
                dom.append(('id', '!=', exclude_id))
            if not self.sudo().search_count(dom):
                return candidate
            candidate = f"{base}-{idx}"
            idx += 1

    # ─── Helpers de Atributos, WhatsApp y JSON-LD ─────────────────────────────
    def get_typed_specs(self):
        """Retorna lista de tuplas (etiqueta, valor_formateado) para tabla técnica y API."""
        self.ensure_one()
        specs = []
        if self.diameter_mm:
            specs.append(('Diámetro (mm)', f"{self.diameter_mm:g} mm"))
        if self.diameter_in:
            specs.append(('Diámetro (pulg)', f"{self.diameter_in:g}\""))
        if self.length_mm:
            specs.append(('Longitud (mm)', f"{self.length_mm:g} mm"))
        if self.thread_spec:
            specs.append(('Rosca', self.thread_spec))
        if self.voltage_v:
            specs.append(('Voltaje', f"{self.voltage_v} V"))
        if self.frequency_hz:
            specs.append(('Frecuencia', f"{self.frequency_hz} Hz"))
        if self.btu_capacity:
            specs.append(('Capacidad BTU', f"{self.btu_capacity:,} BTU"))
        if self.refrigerant_type:
            specs.append(('Refrigerante', self.refrigerant_type))
        if self.capacity_liters_kg:
            specs.append(('Capacidad', f"{self.capacity_liters_kg:g} L/Kg"))
        if self.material:
            specs.append(('Material', self.material))
        return specs

    def get_cross_refs_list(self):
        self.ensure_one()
        if not self.cross_references:
            return []
        return [tok.strip() for tok in re.split(r'[,;\n]+', self.cross_references) if tok.strip()]

    def get_whatsapp_message(self):
        self.ensure_one()
        oem_txt = f" (OEM: {self.oem_part_number})" if self.oem_part_number else ''
        price_txt = f" — ref. ${self.price_usd_ref:,.2f} USD" if self.price_usd_ref else ''
        return (
            f"Hola {self.vendor_id.name}, vi en mirepuestos.com: "
            f"{self.name}{oem_txt}{price_txt}. ¿Tienen disponibilidad hoy?"
        )

    def get_product_json_ld(self, base_url=''):
        self.ensure_one()
        prefix = (base_url or '').rstrip('/')
        url = f"{prefix}/repuesto/{self.slug or self.id}"
        cond_schema = {
            'new_oem': 'https://schema.org/NewCondition',
            'new_replacement': 'https://schema.org/NewCondition',
            'used_imported': 'https://schema.org/UsedCondition',
            'refurbished': 'https://schema.org/RefurbishedCondition',
        }.get(self.condition, 'https://schema.org/NewCondition')
        avail_schema = {
            'available_today': 'https://schema.org/InStock',
            'low_stock': 'https://schema.org/LimitedAvailability',
            'confirm_whatsapp': 'https://schema.org/PreOrder',
        }.get(self.stock_status, 'https://schema.org/InStock')

        data = {
            "@context": "https://schema.org",
            "@type": "Product",
            "name": self.name,
            "url": url,
            "sku": self.part_number_normalized or f"MP-{self.id}",
            "mpn": self.oem_part_number or self.part_number_normalized or f"MP-{self.id}",
            "description": self.geo_summary_text or self.short_summary or self.name,
            "brand": {
                "@type": "Brand",
                "name": self.part_brand_id.name if self.part_brand_id else "Genérico / OEM",
            },
            "offers": {
                "@type": "Offer",
                "url": url,
                "priceCurrency": "USD",
                "price": f"{(self.price_usd_ref or 0.0):.2f}",
                "itemCondition": cond_schema,
                "availability": avail_schema,
                "seller": {
                    "@type": "LocalBusiness",
                    "name": self.vendor_id.name,
                    "taxID": self.vendor_id.rif or self.vendor_id.vat or '',
                    "url": f"{prefix}/tienda/{self.vendor_id.vendor_slug or self.vendor_id.id}",
                },
            },
        }
        if self.image_1920:
            data["image"] = f"{prefix}/web/image/mirepuestos.part.spec/{self.id}/image_1920"
        return json.dumps(data, ensure_ascii=False)

    # ─── Cron de Frescura (active -> to_confirm a los 30-45 días) ─────────────
    @api.model
    def cron_check_part_freshness(self, days_threshold=None):
        """Marca como 'to_confirm' los repuestos activos sin actualización de precio >= umbral."""
        ICP = self.env['ir.config_parameter'].sudo()
        if days_threshold is None:
            try:
                days_threshold = int(ICP.get_param('mirepuestos.freshness_days_to_confirm', 30))
            except (TypeError, ValueError):
                days_threshold = 30
        days_threshold = max(1, days_threshold)
        cutoff = fields.Datetime.now() - timedelta(days=days_threshold)
        stale_parts = self.sudo().search([
            ('lifecycle_status', '=', 'active'),
            '|',
            ('last_price_update', '<=', cutoff),
            '&',
            ('last_price_update', '=', False),
            ('write_date', '<=', cutoff),
        ])
        if stale_parts:
            stale_parts.write({'lifecycle_status': 'to_confirm'})
        return len(stale_parts)

    def action_confirm_price_now(self):
        self.write({
            'last_price_update': fields.Datetime.now(),
            'lifecycle_status': 'active',
        })

    def action_pause_commercial(self):
        self.write({'lifecycle_status': 'paused_commercial'})
