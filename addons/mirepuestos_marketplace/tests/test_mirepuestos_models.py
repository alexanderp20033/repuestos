# -*- coding: utf-8 -*-
import json
from datetime import timedelta
from odoo import fields
from odoo.exceptions import ValidationError
from odoo.tests.common import TransactionCase, tagged
from odoo.addons.mirepuestos_marketplace.models.part_spec import (
    normalize_part_number,
    normalize_cross_references,
)
from odoo.addons.mirepuestos_marketplace.models.res_partner import (
    normalize_rif,
    normalize_whatsapp,
)


@tagged('post_install', '-at_install', 'mirepuestos_marketplace')
class TestMirepuestosModels(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.state_lara = cls.env.ref('mirepuestos_marketplace.state_lara')
        cls.city_bqto = cls.env.ref('mirepuestos_marketplace.city_barquisimeto')
        cls.sec_auto = cls.env.ref('mirepuestos_marketplace.sector_automotive')
        cls.sec_ref = cls.env.ref('mirepuestos_marketplace.sector_refrigeration')
        cls.pay_cashea = cls.env.ref('mirepuestos_marketplace.pay_cashea')
        cls.pay_pm = cls.env.ref('mirepuestos_marketplace.pay_pago_movil')
        cls.brand_denso = cls.env.ref('mirepuestos_marketplace.brand_denso')

        cls.vendor = cls.env['res.partner'].create({
            'name': 'Test Repuestos Barquisimeto C.A.',
            'is_company': True,
            'is_mirepuestos_vendor': True,
            'rif': 'j401112223',
            'whatsapp_number': '04145550101',
            'mp_state_id': cls.state_lara.id,
            'mp_city_id': cls.city_bqto.id,
            'accepts_cashea': True,
            'payment_method_ids': [(6, 0, [cls.pay_cashea.id, cls.pay_pm.id])],
            'sector_ids': [(6, 0, [cls.sec_auto.id, cls.sec_ref.id])],
            'brand_ids': [(6, 0, [cls.brand_denso.id])],
        })

    def test_01_oem_and_rif_normalization(self):
        self.assertEqual(normalize_part_number('90915-YZZD3 / ab'), '90915YZZD3AB')
        self.assertEqual(
            normalize_cross_references('90915-YZZD3, W712/80; PH-3614'),
            '90915YZZD3 W71280 PH3614',
        )
        self.assertEqual(normalize_rif('j401112223'), 'J-40111222-3')
        self.assertEqual(normalize_whatsapp('0414-555-0101'), '584145550101')
        self.assertEqual(self.vendor.rif, 'J-40111222-3')
        self.assertEqual(self.vendor.whatsapp_digits, '584145550101')
        self.assertTrue(self.vendor.vendor_slug)

    def test_02_rif_validation_and_duplicate(self):
        with self.assertRaises(ValidationError):
            self.env['res.partner'].create({
                'name': 'RIF Malo',
                'is_mirepuestos_vendor': True,
                'rif': 'INVALIDO-123',
            })
        with self.assertRaises(ValidationError):
            self.env['res.partner'].create({
                'name': 'Duplicado RIF',
                'is_mirepuestos_vendor': True,
                'rif': 'J-40111222-3',
            })

    def test_03_onboarding_checklist_and_verification(self):
        # Falta foto de fachada -> no puede aprobar verificación básica
        self.assertFalse(self.vendor.onboarding_checklist_ok)
        self.assertIn('Foto real', self.vendor.onboarding_missing_items)
        with self.assertRaises(ValidationError):
            self.vendor.action_mark_basic_verified()

        # Agregamos imagen principal -> checklist completo -> aprueba
        tiny_png = b'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=='
        self.vendor.image_1920 = tiny_png
        self.assertTrue(self.vendor.onboarding_checklist_ok)
        self.vendor.action_mark_basic_verified()
        self.assertEqual(self.vendor.verification_status, 'basic_verified')

    def test_04_part_spec_pricing_geo_and_freshness_cron(self):
        self.env['ir.config_parameter'].sudo().set_param('mirepuestos.bcv_rate_ves', '70.00')
        part = self.env['mirepuestos.part.spec'].create({
            'name': 'Filtro de Aceite Corolla Test',
            'vendor_id': self.vendor.id,
            'sector': 'automotive',
            'part_brand_id': self.brand_denso.id,
            'oem_part_number': '90915-YZZD3',
            'cross_references': 'W712/80, PH-3614',
            'compatible_makes': 'Toyota',
            'compatible_models': 'Corolla',
            'year_from': 2015,
            'year_to': 2024,
            'diameter_mm': 65.0,
            'thread_spec': '3/4-16 UNF',
            'price_usd_ref': 10.0,
            'rate_source': 'bcv',
            'last_price_update': fields.Datetime.now() - timedelta(days=35),
        })
        self.assertEqual(part.part_number_normalized, '90915YZZD3')
        self.assertIn('W71280', part.cross_references_normalized)
        self.assertAlmostEqual(part.price_ves_ref, 700.0, places=2)
        self.assertIn('90915-YZZD3', part.geo_summary_text)
        self.assertTrue(part.is_indexable)

        # JSON-LD Product válido
        ld = json.loads(part.get_product_json_ld('https://mirepuestos.com'))
        self.assertEqual(ld['@type'], 'Product')
        self.assertEqual(ld['mpn'], '90915-YZZD3')
        self.assertEqual(ld['offers']['seller']['taxID'], 'J-40111222-3')

        # Cron frescura: 35 días >= 30 -> to_confirm (sigue indexable)
        count = self.env['mirepuestos.part.spec'].cron_check_part_freshness(days_threshold=30)
        self.assertGreaterEqual(count, 1)
        self.assertEqual(part.lifecycle_status, 'to_confirm')
        self.assertTrue(part.is_indexable)

        # Pausar comercial -> noindex
        part.action_pause_commercial()
        self.assertFalse(part.is_indexable)

        # Confirmar precio hoy -> vuelve a active e indexable
        part.action_confirm_price_now()
        self.assertEqual(part.lifecycle_status, 'active')
        self.assertTrue(part.is_indexable)

    def test_05_lead_click_and_b2b_opportunity(self):
        part = self.env['mirepuestos.part.spec'].create({
            'name': 'Compresor Test 12000 BTU',
            'vendor_id': self.vendor.id,
            'sector': 'refrigeration',
            'btu_capacity': 12000,
            'voltage_v': 220,
            'refrigerant_type': 'R410A',
            'price_usd_ref': 185.0,
        })
        click = self.env['mirepuestos.lead.click'].create({
            'vendor_id': self.vendor.id,
            'part_spec_id': part.id,
            'source': 'web',
            'search_query': 'compresor 12000',
        })
        click.action_create_b2b_opportunity()
        self.assertTrue(click.crm_lead_id)
        self.assertIn('Odoo by Digitalca', click.crm_lead_id.name)
        self.assertEqual(part.lead_click_count, 1)
