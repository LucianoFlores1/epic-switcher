# Epic Switcher — especificación

Herramienta de escritorio para Windows que cambia de cuenta de Epic Games con **un clic**, sin cerrar sesión y volver a iniciarla.

## Cómo guarda la sesión el launcher (verificado en esta máquina)

El Epic Games Launcher nuevo (EGL v2, versión 0.139, instalado en `%LOCALAPPDATA%\Epic Games\Launcher\EpicGamesLauncher.exe`) guarda sus datos en:

```
%LOCALAPPDATA%\com.epicgames.eglv2\
  auth\access-token-prod.dpapi   <- token cifrado con DPAPI (ligado al usuario de Windows)
  auth\auth.json                 <- {"prod": {"account_info": {"email","display_name","cached_at_ms",...}}}
  settings\account\<accountId>\app-settings.json
  api.json, device.json, ...     <- NO tocar
```

**Corrección (v1.1):** la carpeta `auth\` no basta. El refresh token está en el Administrador de credenciales de Windows: es una credencial genérica `credentials.com.epicgames.eglv2.prod` (usuario `credentials`, unos 2500 bytes). Al arrancar, Epic la lee para restaurar la sesión (`Read refresh_token from keychain` → `Session restore successful`). La clave DPoP es de la máquina (`key_location=platform`), no de la cuenta.
La sesión activa = credencial + carpeta `auth\`. Cada perfil guarda las dos; la credencial va serializada y cifrada con DPAPI en `credential.dpapi`. Para cambiar de cuenta: cerrar el launcher, reemplazar `auth\` por la copia guardada de la otra cuenta y volver a abrir el launcher.
La DPAPI cifra para el usuario actual de Windows, así que la copia sirve en la misma PC y con el mismo usuario.

### Reglas importantes
1. **Nunca usar "Cerrar sesión" en Epic**: eso revoca el token en el servidor e invalida la copia guardada. Para añadir una cuenta se vacía `auth\` en local.
2. **Los tokens rotan.** Antes de cambiar, guardar otra vez el `auth\` de la cuenta activa en su perfil, si ya existe uno, para no quedarse con un token viejo.
3. Antes de sobrescribir `auth\`, hacer copia de seguridad en `backups\<timestamp>\` y conservar las 5 más recientes.
4. No registrar, imprimir ni mostrar nunca el contenido de los tokens.
5. El launcher puede escribir `auth\` al cerrarse: copiar solo después de que el proceso haya terminado (esperar hasta 15 s).

## Stack
- Python 3.10 + **tkinter** (biblioteca estándar). Sin dependencias de terceros para ejecutar.
- Pruebas con `unittest` (stdlib), sin tocar el Epic real.

## Estructura
```
epic_switcher/
  __init__.py
  paths.py      # resolución de rutas; se pueden sobrescribir con variables de entorno
  core.py       # lógica: perfiles, detección, cambio, procesos
  app.py        # interfaz tkinter
  __main__.py   # CLI: list | save [nombre] | switch <nombre> | add | gui (por defecto)
run.pyw         # lanza la interfaz sin consola
tests/test_core.py
README.md
```

## paths.py
- `EGL_DIR`: variable de entorno `EPIC_SWITCHER_EGL_DIR`; si no está, `%LOCALAPPDATA%\com.epicgames.eglv2`
- `DATA_DIR`: variable de entorno `EPIC_SWITCHER_DATA_DIR`; si no está, `%APPDATA%\EpicSwitcher`
- `LAUNCHER_EXE`: variable de entorno `EPIC_SWITCHER_LAUNCHER`; si no, la primera ruta que exista de:
  `%LOCALAPPDATA%\Epic Games\Launcher\EpicGamesLauncher.exe`,
  `C:\Program Files (x86)\Epic Games\Launcher\Portal\Binaries\Win64\EpicGamesLauncher.exe`,
  `C:\Program Files\Epic Games\Launcher\Portal\Binaries\Win64\EpicGamesLauncher.exe`;
  si no existe ninguna, abrir el protocolo `com.epicgames.launcher://`.
- Las rutas se resuelven en tiempo de llamada (funciones, no constantes de módulo) para que las pruebas puedan cambiar las variables de entorno.

## core.py — API
- `Profile` (dataclass): `id` (slug), `name`, `email`, `display_name`, `saved_at` (ISO).
- `current_account() -> dict | None`: lee `auth\auth.json` y devuelve `{email, display_name}`, o `None` si no existe o no es válido.
- `list_profiles() -> list[Profile]`, guardados en `DATA_DIR\profiles.json`.
- `save_current(name: str | None = None) -> Profile`: copia `EGL_DIR\auth\` a `DATA_DIR\profiles\<id>\auth\`. El id se deriva del email: un slug más los primeros 8 caracteres hex de sha1(email en minúsculas). Si ya existe, lo actualiza. Lanza `NoActiveSession` si no hay sesión.
- `active_profile_id() -> str | None`: el perfil cuyo email coincide con `current_account()`.
- `switch_to(profile_id, launch=True)`: si el launcher está abierto, lo cierra → guarda otra vez la cuenta activa si tiene perfil → hace backup de `auth\` → reemplaza `auth\` con la copia del perfil (copia atómica: escribir en `auth.tmp` y luego renombrar) → abre el launcher.
- `prepare_add_account(launch=True)`: cierra el launcher → guarda la cuenta activa → backup → borra `auth\` → abre el launcher para que el usuario inicie sesión con la cuenta nueva.
- `delete_profile(profile_id)`, `rename_profile(profile_id, name)`.
- `is_launcher_running()`, `close_launcher(timeout=15)`: usa `tasklist`/`taskkill` sobre `EpicGamesLauncher.exe` y `EpicWebHelper.exe`; primero un cierre normal y, si no responde, `/F`; esperar a que el proceso termine. Las llamadas a subprocess usan `CREATE_NO_WINDOW`.
- `launch_launcher()`.
- Excepciones propias: `SwitcherError`, `NoActiveSession`, `ProfileNotFound`.

## app.py — interfaz (en español, tema oscuro)
- Ventana de unos 420×520 con el título "Epic Switcher".
- Lista de tarjetas, una por cuenta: nombre, email y la etiqueta "ACTIVA" en la cuenta actual. Cada tarjeta tiene un botón grande **"Cambiar"** (desactivado en la activa) y un menú "⋯" con Renombrar y Eliminar.
- Abajo: los botones **"Guardar cuenta actual"** y **"Añadir cuenta"**, más una barra de estado.
- Las operaciones bloqueantes van en un hilo aparte; la interfaz se actualiza con `after()`. Los botones se desactivan mientras dura una operación.
- "Añadir cuenta" pide confirmación antes de actuar y luego muestra este texto: "Inicia sesión con la nueva cuenta en Epic y después pulsa 'Guardar cuenta actual'. No uses 'Cerrar sesión' dentro de Epic."
- Si hay una sesión activa sin perfil guardado, mostrar un aviso que proponga guardarla.

## Pruebas (tests/test_core.py)
Usar directorios temporales mediante las variables de entorno; simular (mock) la gestión de procesos y el arranque del launcher. Casos:
1. `current_account` con un auth.json válido, inexistente o corrupto.
2. `save_current` crea el perfil y su copia; volver a guardar actualiza sin duplicar.
3. `switch_to` deja en `auth\` los bytes del perfil destino, guarda antes la cuenta activa (el token rotado acaba en su perfil) y crea un backup.
4. Los backups se limitan a 5.
5. `prepare_add_account` deja `auth\` vacío o inexistente y la cuenta anterior guardada.
6. `ProfileNotFound` y `NoActiveSession`.

Ejecutar: `python -m unittest discover -s tests -v`. Las pruebas deben pasar todas.

## Riot Games (v1.2)

Verificado en esta máquina: el Riot Client se ejecuta con `--persistence-path=%LOCALAPPDATA%\Riot Games\Riot Client`. La sesión de "Mantener sesión iniciada" está en `Data\RiotGamesPrivateSettings.yaml`, en el bloque `riot-login: persist:` (cookies `ssid`, `sub`, `clid`...). Sin la casilla marcada, `persist: null`. No hay ninguna entrada de Riot en el Administrador de credenciales.

- Identidad de la cuenta: sha256 de la cookie `sub` (PUUID), truncado. El PUUID nunca se guarda en claro en `profiles.json`.
- Nombre: el Riot ID se pide a la API local del cliente (`Config\lockfile`, `/player-account/aliases/v1/active`) solo si el cliente está abierto; si no, lo escribe el usuario.
- Cambiar: cerrar el cliente y los juegos (`RiotClientServices`, `Riot Client`, `VALORANT*`, `LeagueClient*`, `League of Legends`) → guardar la cuenta activa → backup → copiar el archivo del perfil → abrir `RiotClientServices.exe` (ruta en `C:\ProgramData\Riot Games\RiotClientInstalls.json`).
- Añadir cuenta: reemplazar el bloque `riot-login` por `persist: null`, conservando `rso-authenticator.tdid` (id de dispositivo).
- Datos en `%APPDATA%\EpicSwitcher\riot\` (los perfiles de Epic siguen en su sitio de siempre).

### Corrección v1.3.1 (verificado con el cliente real)
- El Riot Client actual **no** usa `riot-login.persist`: con "Mantener sesión iniciada" guarda `psl.authorization.riot-client` (`id_token`, `refresh_token`, `refresh_token_write_count`...). Sin la casilla, `/rso-auth/v1/session` devuelve `persistLogin: false`, no hay refresh token y el cookie jar está vacío: esa sesión no se puede guardar.
- El PUUID (`sub`) y el Riot ID (`acct.game_name#tag_line`) se leen de los claims del `id_token`.
- "Añadir cuenta" vacía `psl` y `riot-login` y conserva `rso-authenticator.tdid`.
- `RiotClientServices.exe` puede requerir elevación: con `subprocess.Popen` da WinError 740, así que se abre con ShellExecute (`os.startfile`).
- Prueba real: después de guardar, cerrar el cliente y volver a abrirlo, la sesión se restauró sola en unos 3 s.
