# Proyecto `mirepuestos.com` — Plan Maestro

Operado por **Comercializadora Digital 2018, C.A. — Digitalca** (`https://www.digitalca.net`).

> **Idea central:** *"Como Mercado Libre, pero sin cobrar comisión; como Facebook Marketplace, pero solo de empresas verificadas."*

---

## 1. ¿Qué es este proyecto?

**`mirepuestos.com`** es un sitio web (hecho sobre **Odoo 20**) donde las **empresas y tiendas de repuestos** se registran, se verifican (RIF, foto real de fachada, métodos de pago como Cashea/Pago Móvil/Zelle/Binance y WhatsApp) y **publican sus productos para vender directo sin pagar comisión por venta**.

### Reglas de planes y límites por tienda
| Plan | Cantidad de productos | Comisión por venta | Renta mensual | Multimedia por producto |
| :--- | :--- | :--- | :--- | :--- |
| **Plan Gratuito** | Hasta **50 productos** | **0%** | **\$0 / mes** | Hasta **4 imágenes** + **1 archivo PDF** (ficha técnica o catálogo) |
| **Plan Básico / Crecimiento** | De **51 a 100 productos** | **0%** | **\$4 a \$5 / mes** (renta mínima) | Hasta **4 imágenes** + **1 archivo PDF** |
| **Escala / Catálogo Grande** | Más de 100 productos | **0%** | Plan superior / **Odoo by Digitalca** | Hasta **4 imágenes** + **1 archivo PDF** + sincronización automática |

### Sectores que cubre
Automotriz · Motos · Refrigeración y A/A · Línea Blanca · Línea Marrón · Agrícola y Maquinaria · Ferretería y Rodamientos · Talleres y Servicios.

### Foco geográfico inicial
Arranque fuerte en **Lara (Barquisimeto / Cabudare)** y el eje centro-occidental (Yaracuy y Portuguesa), escalando al resto de Venezuela.

---

## 2. Etapas del Proyecto

### Etapa 1 (Actual): Sitio Web / PWA en Odoo 20
- Módulo propio: `addons/mirepuestos_marketplace` (ya desplegado y funcionando).
- Registro público de tiendas con RIF, foto de fachada, video corto opcional, Cashea y métodos de pago, sectores y marcas.
- Buscador por pieza, número OEM (con o sin guiones), equivalencias, marca, sector, estado/ciudad y Cashea.
- Fichas técnicas con precios en USD y bolívares, botón de WhatsApp directo y registro de clics (`mirepuestos.lead.click`).
- SEO y GEO integrados (URLs limpias, datos estructurados JSON-LD, `sitemap.xml` segmentado, `robots.txt` y `llms.txt`).
- **Siguiente mejora a construir:** activar dentro del módulo los **límites automáticos de plan** (hasta 50 gratis, renta mínima de \$4–\$5/mes hasta 100 productos, y carga de hasta **4 imágenes + 1 PDF** por producto).

### Etapa 2 (Futura): App Móvil para Compradores
- App iOS/Android pensada **solo para quien compra** (buscar, guardar favoritos/vehículos, comparar tiendas verificadas y abrir WhatsApp).
- Las tiendas siguen administrando sus productos desde el sitio web / Odoo.
- La conexión ya está preparada en la API pública: `/api/v1/mirepuestos/*` (ver [README_ARQUITECTURA_MIREPUESTOS.md](README_ARQUITECTURA_MIREPUESTOS.md)).

---

## 3. Mapa Simple de Dónde Vive Cada Cosa

| ¿Qué buscas? | ¿Dónde está? |
| :--- | :--- |
| **Página web en vivo** | `https://repuestos.digitalca.net` |
| **Catálogo público** | `https://repuestos.digitalca.net/repuestos` |
| **Directorio de tiendas** | `https://repuestos.digitalca.net/tiendas` |
| **Formulario para registrar una tienda** | `https://repuestos.digitalca.net/registrar-tienda` |
| **Panel de administración de Odoo** | `https://repuestos.digitalca.net/web/login` |
| **Código fuente en la nube (GitHub)** | `https://github.com/alexanderp20033/repuestos` (rama `main`) |
| **Servidor donde corre la web** | Servidor de Clientes Digitalca — IP `109.123.247.109` (puerto `8099`, base de datos `repuestos`) |
| **Panel que publica cambios (Coolify)** | `http://109.123.247.109:8000` (App UUID: `wyesjjxtam7kzzrjvnmxhnq8`) |
| **Bóveda segura de contraseñas** | En `https://digitalca.net` → menú **Credenciales** → ficha **`Repuestos - Odoo 20`** (ID `74`). El servidor está en el menú **Servidores** → **`Servidor Secundario 12GB`**. |

> **Regla de seguridad importante:** Las contraseñas, tokens y llaves **NUNCA** se escriben dentro de GitHub ni en archivos públicos. Siempre se consultan en la bóveda segura de `digitalca.net` (con usuario autorizado por tu tío Alexander).

---

## 4. Hoja de Ruta Paso a Paso

1. **Fase 1A — Conocer el proyecto (hoy):**
   - Abrir la web en vivo, recorrer las secciones y leer esta guía junto con [GUIA_Y_PROMPT_PARA_AMBAR.md](GUIA_Y_PROMPT_PARA_AMBAR.md).
2. **Fase 1B — Nuevas reglas de negocio:**
   - Agregar el modelo de planes de tienda (`Plan Gratis: hasta 50 productos` y `Plan Básico: 51 a 100 productos, $4–$5/mes`).
   - Agregar validación y campos en cada producto para permitir **máximo 4 imágenes + 1 archivo PDF**.
   - Mostrar un mensaje claro y amigable cuando una tienda intente subir el producto #51 (invitándola a activar el plan mensual mínimo de \$4–\$5) o una 5ta foto.
3. **Fase 1C — Pruebas y mejoras visuales:**
   - Probar todo con pruebas automáticas y revisar cómo se ve en teléfono y computadora.
4. **Fase 2 — App Móvil de compradores:**
   - Conectar la futura App a `/api/v1/mirepuestos/*`.
