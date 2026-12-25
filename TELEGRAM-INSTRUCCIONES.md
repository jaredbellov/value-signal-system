# Resumen del grupo de Telegram en el panel: cómo activarlo

El flujo **"Resumen del grupo de Telegram (cifrado)"** lee una vez al día (20:40 en Santiago) el grupo
*El CLUB de los DIVIDENDOS* con tu cuenta de Telegram, **solo lectura**: no escribe, no marca mensajes
como leídos, no se une a nada y no abre otros chats. El resumen se guarda **cifrado** en
`telegram_resumen.enc.json`; en la página pública no se ve nada y en el log de GitHub solo salen cantidades.
Se abre en tu panel privado, pestaña **Club Dividendos**, con una clave que solo tú conoces.

Mientras falten los secretos, el flujo corre y termina sin hacer nada.

Son 4 pasos y toman unos 15 minutos. Todo lo haces tú: nadie más ve tu llave ni tus códigos.

---

## 1. Crea tu api_id y api_hash en Telegram

1. Abre https://my.telegram.org en el navegador del computador.
2. Escribe tu teléfono con +56. Telegram te manda un código **a la app de Telegram** (no por SMS). Escríbelo.
3. Entra a **API development tools**.
4. Si te pide crear una aplicación: título `Value Signal`, nombre corto `valuesignal`, plataforma `Desktop`.
   Lo demás puede quedar vacío. Presiona **Create application**.
5. Anota **App api_id** (un número) y **App api_hash** (letras y números). El api_hash es privado.

## 2. Genera la llave de sesión en tu computador

1. Abre una terminal (en Windows: tecla Windows, escribe `cmd`, Enter) en la carpeta de tu copia del repo
   (o descarga `telegram_crear_sesion.py` del repo a cualquier carpeta).
2. Instala la librería de Telegram (una vez):
   ```
   pip install "telethon>=1.36,<2"
   ```
3. Corre el programa:
   ```
   python telegram_crear_sesion.py
   ```
4. Te pide, en orden: api_id, api_hash (no se ve al escribir), tu teléfono con +56, el código que llega a tu
   app de Telegram y, si la tienes activada, tu clave de verificación en dos pasos.
5. Al final muestra:
   - el **número del grupo** (por ejemplo `1234567890 -> El CLUB de los DIVIDENDOS`), y
   - la **llave de sesión**, un texto muy largo.

   Telegram te avisará de un inicio de sesión nuevo llamado **"Value Signal (solo lectura)"**: es este.

> Quien tenga la llave de sesión puede leer y escribir en tu cuenta completa. No la pegues en chats,
> correos ni archivos. Solo va en GitHub (paso 3) y después cierras la ventana.

## 3. Guarda 5 secretos en GitHub

En https://github.com/jaredbellov/value-signal-system → **Settings** → **Secrets and variables** →
**Actions** → **New repository secret**. Crea uno por uno (el nombre exacto, en mayúsculas):

| Nombre | Qué pegar |
|---|---|
| `TELEGRAM_API_ID` | el api_id del paso 1 |
| `TELEGRAM_API_HASH` | el api_hash del paso 1 |
| `TELEGRAM_SESION` | la llave de sesión completa del paso 2 |
| `TELEGRAM_GRUPO_ID` | el número del grupo del paso 2 |
| `VS_RESUMEN_CLAVE` | una clave que inventes, de 12 caracteres o más. Con ella se cifra el resumen y la escribes en el panel para abrirlo. Puede ser la misma de tu cartera. |

GitHub no deja volver a ver un secreto después de guardarlo: si te equivocas, lo reemplazas.

## 4. Primera corrida

1. En el repo → **Actions** → **Resumen del grupo de Telegram (cifrado)** → **Run workflow**.
2. En "Horas hacia atrás" pon `72` para partir con tres días. Presiona **Run workflow**.
3. Cuando termine en verde, avísale a Claude en el canal: revisa la corrida y actualiza el panel.
4. En el panel, pestaña **Club Dividendos**, escribe tu `VS_RESUMEN_CLAVE`. Si marcas
   "Recordar en este equipo", no te la vuelve a pedir en ese navegador.

---

## Qué muestra la pestaña

- **Dividendos que se mencionan**: acción, lo que dice el grupo (monto, fecha, tipo si el mensaje los trae)
  y, al lado, el calendario de dividendos del repo con el **DY de ese pago al precio de hoy**. Si la acción
  no está en el calendario, el último dividendo conocido.
- **Temas con más interés**: los foros del grupo ordenados por mensajes, personas, reacciones y respuestas,
  con las acciones nombradas, las palabras más repetidas y 2 o 3 frases cortas.
- **Compras y ventas que se comentan**, **otras acciones nombradas**, **mensajes con más eco** y los
  **días anteriores** (14 días).

Las frases van cortas, sin nombres de personas, sin enlaces, sin @usuarios, sin teléfonos ni correos.

## Cómo apagarlo o revocar la llave

- **Cerrar la llave (lo más importante):** Telegram → **Ajustes** → **Dispositivos** →
  **Value Signal (solo lectura)** → **Cerrar sesión**. Desde ese momento la llave no sirve para nada,
  la tenga quien la tenga.
- **Apagar el flujo:** en GitHub → Actions → el flujo → menú **···** → **Disable workflow**, o borra el
  secreto `TELEGRAM_SESION`.
- **Si crees que la llave se filtró:** ciérrala en Dispositivos ya, y si quieres, genera otra con el paso 2.

Si Telegram cierra la sesión por su cuenta, la pestaña lo avisa ("la llave ya no es válida") y basta con
repetir el paso 2 y reemplazar `TELEGRAM_SESION`.
