# Arquitectura Técnica — mirepuestos.com (`mirepuestos_marketplace` v20.0.1.0.0)

Operado por **Comercializadora Digital 2018, C.A. — Digitalca** (`https://www.digitalca.net`).

> **Pitch oficial:** *"Como Mercado Libre, pero sin cobrar comisión; como Facebook Marketplace, pero solo de empresas verificadas."*

---

## 1. Estructura de Carpetas del Módulo

```text
addons/mirepuestos_marketplace/
├── __init__.py
├── __manifest__.py
├── security/
│   ├── security.xml                  # Grupos internos: Operador / Administrador
│   └── ir.access.csv                 # Formato Odoo 20 (6 columnas, sin ir.rule)
├── data/
│   ├── mirepuestos_catalog_data.xml  # 8 sectores + FAQs, 7 métodos de pago, estados/ciudades (foco Lara), marcas
│   └── ir_cron_data.xml              # Parámetros BCV/frescura + cron diario (30-45 días -> to_confirm)
├── models/
│   ├── mirepuestos_catalog.py        # Sectores, FAQs, marcas, métodos de pago, estados y ciudades
│   ├── res_partner.py                # Proveedor verificado (RIF, fachada, video, Cashea, checklist, JSON-LD Store)
│   ├── part_spec.py                  # Ficha técnica (OEM normalizado, cross-refs, atributos tipados, Bs/USD, GEO, cron)
│   ├── lead_click.py                 # Tracking clics WhatsApp + upsell B2B a crm.lead
│   └── website.py                    # Extensión _enumerate_pages para sitemap nativo
├── controllers/
│   ├── main.py                       # Portal web/PWA, facetas, URLs canónicas, /registrar-tienda, WA tracking, sitemaps XML
│   └── api_v1.py                     # Contrato REST JSON Fase 2 (App Móvil Compradores)
├── views/                            # Vistas Backend + QWeb Portal SEO/GEO
├── static/                           # icon.png (1.3 KB), CSS mobile-first, JS filtro ciudad/preview fotos
└── tests/                            # Pruebas unitarias de modelos + HttpCase web/SEO/API
```

---

## 2. Normalización OEM y Referencias Cruzadas

En `models/part_spec.py`:
- `normalize_part_number(raw)`: elimina espacios, guiones y símbolos, convierte a mayúsculas (`re.sub(r'[^A-Z0-9]', '', raw.upper())`). Ejemplo: `90915-YZZD3` → `90915YZZD3`.
- `normalize_cross_references(raw_refs)`: divide por `,`, `;`, `/` o salto de línea y almacena los tokens normalizados en `cross_references_normalized`.
- La búsqueda facetada consulta simultáneamente `name`, `oem_part_number`, `part_number_normalized`, `cross_references`, `cross_references_normalized`, `compatible_makes`, `compatible_models`, `engine_or_chassis`, marca y tienda.

---

## 3. Checklist de Validación de Carga (Alta de Tiendas y Repuestos)

Antes de aprobar una tienda (`action_mark_basic_verified` / `action_mark_premium_verified`), el sistema valida automáticamente:
1. **RIF venezolano** en formato válido (`V/E/J/G/P-XXXXXXXX-X`) y único entre tiendas.
2. **Foto real de fachada o local** (`facade_photo_ids` o `image_1920`, JPG/PNG/WebP ≤ 5 MB).
3. **Video corto opcional del local** (`local_video_url`, Reel/YouTube/TikTok).
4. **Número de WhatsApp** normalizado en formato internacional (`58...`).
5. **Al menos 1 método de pago** (Cashea, Pago Móvil, Zelle, Binance, Efectivo USD, Transferencia Bs, Punto de Venta).
6. **Al menos 1 sector / rubro** (Automotriz, Motos, Refrigeración, Línea Blanca, Línea Marrón, Agrícola, Ferretería/Rodamientos, Talleres).
7. **Estado y ciudad** (foco inicial Lara: Barquisimeto, Cabudare, Carora, El Tocuyo, Quíbor).
8. **Moneda y tasa** en repuestos (`price_usd_ref` ≥ 0, `rate_source` = `bcv` o `reference`, cálculo automático en Bs desde `res.currency.rate` o `mirepuestos.bcv_rate_ves`).

---

## 4. Supuestos por Defecto

- **Tasa referencial BCV:** configurable en `ir.config_parameter` (`mirepuestos.bcv_rate_ves`, por defecto `65.00` hasta conectar tasa oficial diaria o `res.currency.rate`).
- **Umbral de frescura:** `30` días (`mirepuestos.freshness_days_to_confirm`, ajustable entre 30 y 45 días). Al cumplirse, el cron pasa la ficha de `active` a `to_confirm` (sigue indexada con aviso visible). `paused_commercial` recibe `noindex` y se excluye de sitemaps.
- **Sin couriers ni escrow en Fase 1:** el cierre ocurre directamente por WhatsApp entre comprador y tienda verificada; cada clic queda registrado en `mirepuestos.lead.click` para el embudo B2B **Odoo by Digitalca**.
- **Odoo 20.0:** se usa `security/ir.access.csv` (6 columnas) sin `ir.rule` y rutas JSON REST con `request.make_json_response`.

---

## 5. Contrato API REST — Fase 2 (App Móvil Exclusiva para Compradores)

Base: `https://repuestos.digitalca.net/api/v1/mirepuestos` (CORS habilitado).

| Método | Endpoint | Parámetros / Body | Respuesta |
| :--- | :--- | :--- | :--- |
| `GET` | `/facets` | — | Sectores, estados/ciudades, marcas, métodos de pago, condiciones, estados de stock y `bcv_rate_ves`. |
| `GET` | `/catalog` | `q`, `sector`, `state`, `city`, `brand`, `cashea`, `verified`, `page`, `limit` | `{ total, page, limit, items: [...] }` con `oem_part_number`, `part_number_normalized`, precios USD/Bs, `vendor` y `whatsapp_url`. |
| `GET` | `/parts/<slug>` | — | Ficha completa con `attributes` tipados y `geo_summary`. |
| `GET` | `/vendors` | `state`, `city`, `cashea` | Listado de tiendas verificadas y fotos de fachada. |
| `GET` | `/vendors/<slug>` | — | Perfil de tienda + `parts` publicados. |
| `POST` | `/leads/click` | `{ vendor_id, part_spec_id?, search_query? }` | `201 Created` `{ ok: true, lead_id, whatsapp_url }`. |
