# -*- coding: utf-8 -*-
from odoo import api, fields, models, _


class MirepuestosLeadClick(models.Model):
    _name = 'mirepuestos.lead.click'
    _description = 'Clic / Lead de WhatsApp (mirepuestos.com)'
    _order = 'click_date desc, id desc'

    name = fields.Char(string='Referencia', compute='_compute_name', store=True)
    click_date = fields.Datetime(string='Fecha y Hora', default=fields.Datetime.now, required=True, index=True)
    part_spec_id = fields.Many2one('mirepuestos.part.spec', string='Repuesto Consultado', ondelete='set null', index=True)
    vendor_id = fields.Many2one('res.partner', string='Tienda / Proveedor', required=True, ondelete='cascade', index=True)
    vendor_state_id = fields.Many2one(related='vendor_id.mp_state_id', string='Estado', store=True)
    vendor_city_id = fields.Many2one(related='vendor_id.mp_city_id', string='Ciudad', store=True)
    part_sector = fields.Selection(related='part_spec_id.sector', string='Sector', store=True)
    source = fields.Selection([
        ('web', 'Portal Web / PWA'),
        ('mobile_app', 'App Móvil (Fase 2)'),
        ('vendor_profile', 'Perfil de Tienda'),
    ], string='Canal', default='web', required=True)
    search_query = fields.Char(string='Búsqueda / OEM Previo')
    referrer = fields.Char(string='URL de Origen')
    user_agent = fields.Char(string='Dispositivo / Navegador')
    ip_address = fields.Char(string='IP Visitante')
    crm_lead_id = fields.Many2one('crm.lead', string='Oportunidad CRM (Odoo by Digitalca)', readonly=True)

    @api.depends('vendor_id.name', 'part_spec_id.name', 'click_date')
    def _compute_name(self):
        for rec in self:
            v = rec.vendor_id.name if rec.vendor_id else 'Tienda'
            p = rec.part_spec_id.name if rec.part_spec_id else 'Perfil directo'
            rec.name = f"WA: {v} — {p[:45]}"

    def action_create_b2b_opportunity(self):
        """Convierte los clics de WhatsApp de la tienda en oportunidad B2B de Odoo by Digitalca."""
        self.ensure_one()
        if self.crm_lead_id:
            return {
                'type': 'ir.actions.act_window',
                'name': _('Oportunidad B2B Digitalca'),
                'res_model': 'crm.lead',
                'res_id': self.crm_lead_id.id,
                'view_mode': 'form',
                'target': 'current',
            }
        total_clicks = self.search_count([('vendor_id', '=', self.vendor_id.id)])
        lead = self.env['crm.lead'].sudo().create({
            'name': f"Upsell Odoo by Digitalca — {self.vendor_id.name} ({total_clicks} leads WA)",
            'partner_id': self.vendor_id.id,
            'email_from': self.vendor_id.email or False,
            'phone': self.vendor_id.whatsapp_number or self.vendor_id.phone or False,
            'type': 'opportunity',
            'description': (
                f"Tienda verificada en mirepuestos.com con {total_clicks} clic(s) de clientes hacia WhatsApp.\n"
                f"RIF: {self.vendor_id.rif or 'Por validar'}\n"
                f"Ubicación: {self.vendor_id.mp_city_id.name or ''}, {self.vendor_id.mp_state_id.name or ''}\n"
                f"Propuesta: Inventario único, facturación/localización fiscal, tickets de taller y publicación automática."
            ),
        })
        self.crm_lead_id = lead.id
        return {
            'type': 'ir.actions.act_window',
            'name': _('Oportunidad B2B Digitalca'),
            'res_model': 'crm.lead',
            'res_id': lead.id,
            'view_mode': 'form',
            'target': 'current',
        }
