# -*- coding: utf-8 -*-
import io
import json
from odoo.tests.common import HttpCase, tagged


@tagged('post_install', '-at_install', 'mirepuestos_marketplace')
class TestMirepuestosWebSeo(HttpCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.state_lara = cls.env.ref('mirepuestos_marketplace.state_lara')
        cls.city_bqto = cls.env.ref('mirepuestos_marketplace.city_barquisimeto')
        cls.sec_auto = cls.env.ref('mirepuestos_marketplace.sector_automotive')
        cls.pay_cashea = cls.env.ref('mirepuestos_marketplace.pay_cashea')
        cls.brand_bosch = cls.env.ref('mirepuestos_marketplace.brand_bosch')

        cls.vendor = cls.env['res.partner'].create({
            'name': 'WebTest Repuestos Lara C.A.',
            'is_company': True,
            'is_mirepuestos_vendor': True,
            'rif': 'J-40999888-1',
            'whatsapp_number': '+584145559988',
            'mp_state_id': cls.state_lara.id,
            'mp_city_id': cls.city_bqto.id,
            'accepts_cashea': True,
            'verification_status': 'basic_verified',
            'payment_method_ids': [(6, 0, [cls.pay_cashea.id])],
            'sector_ids': [(6, 0, [cls.sec_auto.id])],
            'brand_ids': [(6, 0, [cls.brand_bosch.id])],
        })

        cls.part = cls.env['mirepuestos.part.spec'].create({
            'name': 'Pastillas de Freno Bosch Corolla WebTest',
            'vendor_id': cls.vendor.id,
            'sector': 'automotive',
            'part_brand_id': cls.brand_bosch.id,
            'oem_part_number': '04465-12610',
            'cross_references': 'D1210, BP-1210',
            'compatible_makes': 'Toyota',
            'compatible_models': 'Corolla',
            'price_usd_ref': 38.50,
            'stock_status': 'available_today',
            'lifecycle_status': 'active',
            'is_published': True,
        })

        cls.paused_part = cls.env['mirepuestos.part.spec'].create({
            'name': 'Pieza Pausada NoIndex WebTest',
            'vendor_id': cls.vendor.id,
            'sector': 'automotive',
            'oem_part_number': 'PAUSED-001',
            'price_usd_ref': 20.0,
            'lifecycle_status': 'paused_commercial',
            'is_published': True,
        })

    def test_01_home_and_pwa_and_seo(self):
        r = self.url_open('/')
        self.assertEqual(r.status_code, 200)
        body = r.text
        self.assertIn('Como Mercado Libre, pero sin cobrar comisión', body)
        self.assertIn('manifest.webmanifest', body)
        self.assertIn('FAQPage', body)
        self.assertIn('Barquisimeto', body)

        rm = self.url_open('/manifest.webmanifest')
        self.assertEqual(rm.status_code, 200)
        manifest = json.loads(rm.text)
        self.assertEqual(manifest['short_name'], 'mirepuestos')

    def test_02_catalog_facets_and_empty_noindex(self):
        r = self.url_open('/repuestos?q=0446512610&cashea=1&state=lara')
        self.assertEqual(r.status_code, 200)
        self.assertIn('Pastillas de Freno Bosch Corolla WebTest', r.text)

        # Faceta vacía -> noindex
        re_empty = self.url_open('/repuestos?q=ZZZNOEXISTE999888')
        self.assertEqual(re_empty.status_code, 200)
        self.assertIn('<meta name="robots" content="noindex, follow"/>', re_empty.text)

    def test_03_part_detail_geo_jsonld_and_paused_noindex(self):
        import re
        r = self.url_open(f'/repuesto/{self.part.slug}')
        self.assertEqual(r.status_code, 200)
        self.assertIn('Resumen Técnico Verificable', r.text)
        self.assertIn('04465-12610', r.text)
        lds = re.findall(r'<script type="application/ld\+json">(.*?)</script>', r.text, re.S)
        parsed = [json.loads(block.strip()) for block in lds]
        self.assertTrue(any(p.get('@type') == 'Product' and p.get('mpn') == '04465-12610' for p in parsed))

        rp = self.url_open(f'/repuesto/{self.paused_part.slug}')
        self.assertEqual(rp.status_code, 200)
        self.assertIn('<meta name="robots" content="noindex, follow"/>', rp.text)

    def test_04_vendor_profile_and_whatsapp_tracking(self):
        r = self.url_open(f'/tienda/{self.vendor.vendor_slug}')
        self.assertEqual(r.status_code, 200)
        self.assertIn('J-40999888-1', r.text)
        self.assertIn('LocalBusiness', r.text)

        # Tracking click sin seguir redirect externo wa.me
        before = self.env['mirepuestos.lead.click'].sudo().search_count([('vendor_id', '=', self.vendor.id)])
        rw = self.url_open(f'/mirepuestos/wa/{self.part.id}?q=corolla', allow_redirects=False)
        self.assertIn(rw.status_code, (302, 303))
        self.assertIn('wa.me/584145559988', rw.headers.get('Location', ''))
        after = self.env['mirepuestos.lead.click'].sudo().search_count([('vendor_id', '=', self.vendor.id)])
        self.assertEqual(after, before + 1)

    def test_05_sitemaps_and_robots(self):
        for path in ('/mirepuestos-sitemap.xml', '/sitemap-categorias.xml', '/sitemap-tiendas.xml', '/sitemap-repuestos.xml', '/robots.txt'):
            r = self.url_open(path)
            self.assertEqual(r.status_code, 200, f"Falló {path}")
        rs = self.url_open('/sitemap-repuestos.xml')
        self.assertIn(self.part.slug, rs.text)
        self.assertNotIn(self.paused_part.slug, rs.text)

    def test_06_api_v1_mobile_contract(self):
        rf = self.url_open('/api/v1/mirepuestos/facets')
        self.assertEqual(rf.status_code, 200)
        fdata = json.loads(rf.text)
        self.assertGreaterEqual(len(fdata['sectors']), 8)

        rc = self.url_open('/api/v1/mirepuestos/catalog?q=0446512610&cashea=1')
        self.assertEqual(rc.status_code, 200)
        cdata = json.loads(rc.text)
        self.assertGreaterEqual(cdata['total'], 1)

        rp = self.url_open('/api/v1/mirepuestos/leads/click', data=json.dumps({
            'vendor_id': self.vendor.id,
            'part_spec_id': self.part.id,
            'search_query': 'app-test',
        }), headers={'Content-Type': 'application/json'})
        self.assertEqual(rp.status_code, 201)
        pdata = json.loads(rp.text)
        self.assertTrue(pdata.get('ok'))
        self.assertIn('wa.me', pdata.get('whatsapp_url', ''))

    def test_07_vendor_registration_get_and_post(self):
        import base64
        import re

        r_get = self.url_open('/registrar-tienda')
        self.assertEqual(r_get.status_code, 200)
        for token_word in ('name="rif"', 'name="facade_photos"', 'name="accepts_cashea"', 'name="sector_ids"', 'name="brand_ids"'):
            self.assertIn(token_word, r_get.text)

        m = re.search(r'name="csrf_token"[^>]*value="([^"]+)"', r_get.text)
        self.assertTrue(m, "No se encontró csrf_token en /registrar-tienda")
        csrf_token = m.group(1)

        tiny_png = base64.b64decode(
            'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=='
        )
        pay_pm = self.env.ref('mirepuestos_marketplace.pay_pago_movil')
        form_data = {
            'csrf_token': csrf_token,
            'name': 'Registro Test Autopartes Barquisimeto C.A.',
            'rif': 'J-40777666-5',
            'whatsapp_number': '04145557766',
            'email': 'contacto@registrotest.com',
            'mp_state_id': str(self.state_lara.id),
            'mp_city_id': str(self.city_bqto.id),
            'street': 'Av. Venezuela con Calle 22, Barquisimeto',
            'accepts_cashea': '1',
            'payment_method_ids': [str(self.pay_cashea.id), str(pay_pm.id)],
            'sector_ids': [str(self.sec_auto.id)],
            'brand_ids': [str(self.brand_bosch.id)],
            'other_brands_text': 'Mahle, Valeo',
            'wants_odoo_digitalca': '1',
        }
        files = [('facade_photos', ('fachada_test.png', io.BytesIO(tiny_png), 'image/png'))]
        r_post = self.url_open('/registrar-tienda', data=form_data, files=files)
        self.assertEqual(r_post.status_code, 200)
        self.assertIn('Registro recibido', r_post.text)

        vendor = self.env['res.partner'].sudo().search([('rif', '=', 'J-40777666-5')], limit=1)
        self.assertTrue(vendor)
        self.assertTrue(vendor.is_mirepuestos_vendor)
        self.assertTrue(vendor.accepts_cashea)
        self.assertEqual(len(vendor.facade_photo_ids), 1)
        self.assertIn('Mahle', vendor.get_all_brands_list())
        lead = self.env['crm.lead'].sudo().search([('partner_id', '=', vendor.id)], limit=1)
        self.assertTrue(lead)
