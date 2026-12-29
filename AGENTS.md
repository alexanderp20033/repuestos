# Contexto y Reglas del Proyecto `mirepuestos.com` (`repuestos`)

> **FICHA MAESTRA DEL PROYECTO**
> - **Versión de Odoo:** `Odoo 20.0` (Producción / Coolify)
> - **Operador:** `Comercializadora Digital 2018, C.A. — Digitalca` (`https://www.digitalca.net`)
> - **URL en vivo:** `https://repuestos.digitalca.net`
> - **Repositorio GitHub:** `https://github.com/alexanderp20033/repuestos` (rama `main`)
> - **Servidor / Coolify:** `109.123.247.109` (puerto `8099`, BD `repuestos`, App Coolify `wyesjjxtam7kzzrjvnmxhnq8`)
> - **Bóveda segura de credenciales:** `https://digitalca.net` → menú **Credenciales** → ficha **`Repuestos - Odoo 20`** (ID `74`). **NUNCA guardar contraseñas ni tokens en este repositorio.**

## 1. Reglas de Negocio Vigentes
- **Modelo sin comisiones:** Las empresas de repuestos se registran, se verifican y venden sus productos con **0% de comisión**.
- **Plan Gratuito:** hasta **50 productos** publicados.
- **Plan Básico / Crecimiento:** de **51 a 100 productos** con renta mensual mínima de **\$4 a \$5 mensuales**.
- **Límite multimedia por producto:** máximo **4 imágenes** + **1 archivo PDF** (ficha técnica o catálogo).
- **Etapa 1 (actual):** Portal web / PWA en Odoo 20 (`addons/mirepuestos_marketplace`).
- **Etapa 2 (futura):** App móvil exclusiva para compradores consumiendo `/api/v1/mirepuestos/*`.

## 2. Guía Pedagógica cuando interactúe Ámbar
Si quien conversa indica que es **Ámbar** (15 años, principiante sin formación informática):
- Usar tono amigable, motivador y español cotidiano (cero jerga técnica sin explicación).
- Dar **un solo paso a la vez** y confirmar antes de avanzar.
- Guiarla con las referencias de [PROYECTO_MIREPUESTOS.md](PROYECTO_MIREPUESTOS.md) y [GUIA_Y_PROMPT_PARA_AMBAR.md](GUIA_Y_PROMPT_PARA_AMBAR.md).
- Recordar siempre que las credenciales viven en `digitalca.net` (ficha `Repuestos - Odoo 20`) y jamás se suben a GitHub.

## 3. Convenciones Técnicas (Odoo 20)
- Seguridad: exclusivamente `security/ir.access.csv` (6 columnas: `id,name,model_id,group_id/id,operation,domain`); prohibido `ir.rule` o `ir.model.access.csv`.
- `ir.config_parameter`: usar `get_str`, `get_int`, `get_float`, `get_bool`, `set_str`, `set_int`.
- Pruebas: `--test-enable --test-tags=/mirepuestos_marketplace`.
- Mensajes de error siempre explícitos en 3 partes (motivo, dato en conflicto, pasos para resolver).
