# -*- coding: utf-8 -*-
{
    'name': 'MiRepuestos.com - Marketplace Técnico de Repuestos',
    'version': '20.0.1.0.0',
    'category': 'Website/eCommerce',
    'summary': 'Portal multi-proveedor de repuestos verificados para Venezuela (SEO/GEO, PWA, WhatsApp Leads y API Fase 2).',
    'description': """
        Módulo y portal web mirepuestos.com operado por Comercializadora Digital 2018, C.A. (Digitalca).
        - Registro y verificación gratuita de tiendas (RIF validado, fotos de fachada, video local, Cashea y métodos de pago).
        - Catálogo técnico multi-rubro (automotriz, motos, refrigeración, línea blanca, línea marrón, agrícola, ferretería/rodamientos y talleres).
        - Normalización de números de parte OEM y referencias cruzadas.
        - Búsqueda facetada por proveedor, estado/ciudad, Cashea, verificación, sector, marca y atributos tipados.
        - SEO + GEO: URLs canónicas, JSON-LD (Product, LocalBusiness/Store, FAQPage), Resumen Técnico Verificable, sitemaps segmentados, robots.txt y llms.txt.
        - Tracking de clics WhatsApp (mirepuestos.lead.click) y embudo B2B hacia CRM Odoo by Digitalca.
        - Cron de frescura (active -> to_confirm a los 30-45 días; noindex en paused_commercial).
        - API REST JSON v1 (/api/v1/mirepuestos/*) lista para App Móvil de compradores (Fase 2).
    """,
    'author': 'Comercializadora Digital 2018, C.A. - Digitalca',
    'website': 'https://www.digitalca.net',
    'license': 'LGPL-3',
    'depends': [
        'base',
        'mail',
        'contacts',
        'product',
        'crm',
        'website',
        'portal',
        'auth_signup',
    ],
    'data': [
        'security/security.xml',
        'security/ir.access.csv',
        'data/mirepuestos_catalog_data.xml',
        'data/ir_cron_data.xml',
        'views/catalog_views.xml',
        'views/res_partner_views.xml',
        'views/part_spec_views.xml',
        'views/lead_click_views.xml',
        'views/mirepuestos_menus.xml',
        'views/website_layout_seo.xml',
        'views/portal_home.xml',
        'views/portal_catalog.xml',
        'views/portal_part_detail.xml',
        'views/portal_vendors.xml',
        'views/portal_vendor_register.xml',
    ],
    'assets': {
        'web.assets_frontend': [
            'mirepuestos_marketplace/static/src/css/mirepuestos.css',
            'mirepuestos_marketplace/static/src/js/mirepuestos.js',
        ],
    },
    'installable': True,
    'application': True,
}
