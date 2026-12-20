<p align="center"><img src="assets/logo.png" width="128" alt="Logo de Epic Switcher"></p>

# Epic Switcher

Cambia de cuenta de Epic Games con un clic, sin cerrar sesión y volver a iniciarla.

## Uso

Abre `EpicSwitcher.exe` (ver *Generar el .exe*). También puedes abrir `run.pyw` o ejecutar `python -m epic_switcher`.

### Primera vez: registrar tus cuentas
1. Abre Epic con tu cuenta A y pulsa **Guardar cuenta actual**.
2. Pulsa **Añadir cuenta**. Epic se cierra, la cuenta A se guarda y Epic se vuelve a abrir sin sesión.
3. Inicia sesión con la cuenta B. Si el inicio de sesión se abre en el navegador y entra solo con la cuenta A, cierra la sesión **en la web de Epic del navegador** (eso no afecta a la sesión guardada) y entra con B.
4. Pulsa **Guardar cuenta actual**.
5. Repite los pasos 2 a 4 con cada cuenta que quieras añadir.

Después, cada cuenta tiene su botón **Cambiar**.

### Línea de comandos (útil para accesos directos)
```
python -m epic_switcher list
python -m epic_switcher switch "Nombre"
python -m epic_switcher save [nombre]
python -m epic_switcher add
```

## Importante
- **No uses "Cerrar sesión" dentro de Epic**: invalida en el servidor la sesión guardada de esa cuenta. Si te pasa, vuelve a iniciar sesión con esa cuenta y guárdala otra vez.
- Si una cuenta no se usa durante mucho tiempo, su sesión puede caducar. En ese caso, inicia sesión de nuevo y guárdala.
- Antes de cada cambio, el switcher guarda otra vez la cuenta activa (los tokens se renuevan) y hace una copia de seguridad en `%APPDATA%\EpicSwitcher\backups` (conserva las 5 últimas).
- Las sesiones se guardan en `%APPDATA%\EpicSwitcher\profiles`, cifradas con la protección de Windows (DPAPI): solo sirven para tu usuario en esta PC.
- Las cuentas guardadas con la v1.0.0 hay que guardarlas de nuevo (esa versión no copiaba la credencial y por eso el cambio no hacía nada).
- Al cambiar se cierra el launcher, pero no los juegos que tengas abiertos.

## Cómo funciona
El Epic Games Launcher (EGL v2) guarda la sesión en dos sitios:
- la credencial de Windows `credentials.com.epicgames.eglv2.prod`, con el *refresh token* que Epic usa para entrar solo al abrirse;
- la carpeta `%LOCALAPPDATA%\com.epicgames.eglv2\auth\`, con la caché del access token y los datos de la cuenta.

El switcher cierra el launcher, cambia **las dos** por la copia de la cuenta elegida y lo vuelve a abrir. Los detalles están en `SPEC.md`.

## Pruebas
```
python -m unittest discover -s tests -v
```

## Generar el .exe
```
powershell -ExecutionPolicy Bypass -File build.ps1
```
Crea `dist\EpicSwitcher.exe` (un solo archivo, con el logo como icono). El logo se genera con `tools/make_logo.py`.
