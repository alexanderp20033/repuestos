# -*- coding: utf-8 -*-
from odoo import models


class Website(models.Model):
    _inherit = 'website'

    def _enumerate_pages(self, query_string=None, force=False, ignore_custom_homepage=False):
        """Agrega URLs canónicas de mirepuestos.com al sitemap nativo de Odoo."""
        res = list(super()._enumerate_pages(
            query_string=query_string,
            force=force,
            ignore_custom_homepage=ignore_custom_homepage,
        ))
        seen = {item.get('loc') for item in res if isinstance(item, dict)}

        def add_loc(loc):
            if loc not in seen:
                if not query_string or query_string.lower() in loc.lower():
                    res.append({'loc': loc})
                    seen.add(loc)

        for static_loc in ('/repuestos', '/tiendas', '/registrar-tienda'):
            add_loc(static_loc)

        for sec in self.env['mirepuestos.sector'].sudo().search([('active', '=', True)]):
            add_loc(f"/repuestos/sector/{sec.slug}")

        for st in self.env['mirepuestos.venezuela.state'].sudo().search([('active', '=', True)]):
            add_loc(f"/repuestos/estado/{st.slug}")

        for vendor in self.env['res.partner'].sudo().search([
            ('is_mirepuestos_vendor', '=', True),
            ('is_indexable', '=', True),
            ('vendor_slug', '!=', False),
        ], limit=500):
            add_loc(f"/tienda/{vendor.vendor_slug}")

        for part in self.env['mirepuestos.part.spec'].sudo().search([
            ('is_indexable', '=', True),
            ('slug', '!=', False),
        ], limit=1000):
            add_loc(f"/repuesto/{part.slug}")

        return res
