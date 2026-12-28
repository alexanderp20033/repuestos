# -*- coding: utf-8 -*-
import re
import unicodedata
from odoo import api, fields, models, _
from odoo.exceptions import ValidationError


def slugify_text(value):
    """Genera un slug URL limpio (minúsculas, guiones, sin acentos ni símbolos)."""
    if not value:
        return ''
    nfkd = unicodedata.normalize('NFKD', value)
    ascii_str = ''.join(c for c in nfkd if not unicodedata.combining(c))
    ascii_str = ascii_str.lower()
    ascii_str = re.sub(r'[^a-z0-9]+', '-', ascii_str)
    return ascii_str.strip('-')


class MirepuestosSector(models.Model):
    _name = 'mirepuestos.sector'
    _description = 'Sector / Rubro de Repuestos'
    _order = 'sequence asc, name asc'

    name = fields.Char(string='Sector', required=True)
    code = fields.Selection([
        ('automotive', 'Automotriz'),
        ('motos', 'Motos'),
        ('refrigeration', 'Refrigeración y A/A'),
        ('white_goods', 'Línea Blanca'),
        ('brown_goods', 'Línea Marrón'),
        ('agricultural', 'Agrícola y Maquinaria'),
        ('hardware_bearings', 'Ferretería y Rodamientos'),
        ('workshops', 'Talleres y Servicios'),
    ], string='Código Técnico', required=True, index=True)
    slug = fields.Char(string='Slug URL', required=True, index=True)
    sequence = fields.Integer(default=10)
    icon_class = fields.Char(string='Clase Icono FontAwesome', default='fa-cogs')
    short_description = fields.Char(string='Descripción Corta')
    seo_description = fields.Text(string='Descripción SEO / GEO')
    active = fields.Boolean(default=True)
    faq_ids = fields.One2many('mirepuestos.sector.faq', 'sector_id', string='Preguntas Frecuentes (FAQPage)')
    part_count = fields.Integer(string='Repuestos Activos', compute='_compute_counts')
    vendor_count = fields.Integer(string='Tiendas en el Sector', compute='_compute_counts')

    @api.depends()
    def _compute_counts(self):
        PartSpec = self.env['mirepuestos.part.spec'].sudo()
        Partner = self.env['res.partner'].sudo()
        for rec in self:
            rec.part_count = PartSpec.search_count([
                ('sector', '=', rec.code),
                ('is_published', '=', True),
                ('lifecycle_status', 'in', ('active', 'to_confirm')),
            ])
            rec.vendor_count = Partner.search_count([
                ('is_mirepuestos_vendor', '=', True),
                ('sector_ids', 'in', [rec.id]),
                ('lifecycle_status', 'in', ('active', 'to_confirm')),
            ])

    @api.constrains('slug', 'code')
    def _check_slug_unique(self):
        for rec in self:
            if not rec.slug or not re.match(r'^[a-z0-9-]+$', rec.slug):
                raise ValidationError(
                    _("No se puede guardar el sector porque el enlace corto (slug) contiene caracteres no permitidos.\n\n"
                      "• Dato en conflicto: Sector '%s' con slug '%s'.\n\n"
                      "• Cómo solucionarlo:\n"
                      "  1. Escriba el slug solo con letras minúsculas, números y guiones (por ejemplo: linea-blanca).\n"
                      "  2. Vuelva a guardar.")
                    % (rec.name or '', rec.slug or '')
                )
            dup_slug = self.search_count([('id', '!=', rec.id), ('slug', '=', rec.slug)])
            if dup_slug:
                raise ValidationError(_("El slug '%s' ya está siendo usado por otro sector.") % rec.slug)
            dup_code = self.search_count([('id', '!=', rec.id), ('code', '=', rec.code)])
            if dup_code:
                raise ValidationError(_("El código '%s' ya está siendo usado por otro sector.") % rec.code)


class MirepuestosSectorFaq(models.Model):
    _name = 'mirepuestos.sector.faq'
    _description = 'Pregunta Frecuente por Sector (JSON-LD FAQPage)'
    _order = 'sequence asc, id asc'

    sector_id = fields.Many2one('mirepuestos.sector', string='Sector', required=True, ondelete='cascade')
    sequence = fields.Integer(default=10)
    question = fields.Char(string='Pregunta', required=True)
    answer = fields.Text(string='Respuesta Directa (Fact-First)', required=True)
    active = fields.Boolean(default=True)


class MirepuestosPartBrand(models.Model):
    _name = 'mirepuestos.part.brand'
    _description = 'Marca de Repuesto o Equipo'
    _order = 'name asc'

    name = fields.Char(string='Marca', required=True, index=True)
    slug = fields.Char(string='Slug URL', required=True, index=True)
    country_origin = fields.Char(string='País de Origen')
    is_featured = fields.Boolean(string='Destacada', default=False)
    sector_ids = fields.Many2many('mirepuestos.sector', string='Sectores Asociados')
    active = fields.Boolean(default=True)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not vals.get('slug') and vals.get('name'):
                vals['slug'] = slugify_text(vals['name'])
        return super().create(vals_list)


class MirepuestosPaymentMethod(models.Model):
    _name = 'mirepuestos.payment.method'
    _description = 'Método de Pago Aceptado en Tienda'
    _order = 'sequence asc, name asc'

    name = fields.Char(string='Método de Pago', required=True)
    code = fields.Char(string='Código', required=True, index=True)
    sequence = fields.Integer(default=10)
    badge_color = fields.Char(string='Color Etiqueta CSS', default='secondary')
    is_installment = fields.Boolean(string='Es Financiamiento en Cuotas (ej. Cashea)', default=False)
    active = fields.Boolean(default=True)


class MirepuestosVenezuelaState(models.Model):
    _name = 'mirepuestos.venezuela.state'
    _description = 'Estado de Venezuela'
    _order = 'is_priority desc, sequence asc, name asc'

    name = fields.Char(string='Estado', required=True, index=True)
    slug = fields.Char(string='Slug URL', required=True, index=True)
    sequence = fields.Integer(default=50)
    is_priority = fields.Boolean(string='Región Prioritaria (Lanzamiento)', default=False)
    city_ids = fields.One2many('mirepuestos.venezuela.city', 'state_id', string='Ciudades')
    active = fields.Boolean(default=True)


class MirepuestosVenezuelaCity(models.Model):
    _name = 'mirepuestos.venezuela.city'
    _description = 'Ciudad de Venezuela'
    _order = 'is_priority desc, sequence asc, name asc'

    name = fields.Char(string='Ciudad', required=True, index=True)
    slug = fields.Char(string='Slug URL', required=True, index=True)
    state_id = fields.Many2one('mirepuestos.venezuela.state', string='Estado', required=True, ondelete='cascade')
    sequence = fields.Integer(default=50)
    is_priority = fields.Boolean(string='Ciudad Prioritaria', default=False)
    active = fields.Boolean(default=True)
