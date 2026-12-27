# repaper-linux

Cliente libre para Linux (probado para Ubuntu) para las tabletas **ISKN Repaper / Slate**. Está escrito desde cero a partir de la ingeniería inversa del protocolo; los detalles están en [docs/PROTOCOLO.md](docs/PROTOCOLO.md).

Solo usa Python 3 y Tkinter, sin otras dependencias.

## Instalación

Instala Tkinter:

```bash
sudo apt install python3-tk
```

Copia la regla udev, que permite usar la tableta sin sudo:

```bash
sudo cp udev/70-repaper.rules /etc/udev/rules.d/
```

Recarga las reglas:

```bash
sudo udevadm control --reload && sudo udevadm trigger
```

Después, desconecta y vuelve a conectar la tableta. La regla también da acceso a
`/dev/uinput`, que necesita el modo tableta gráfica.

Opcional, para quitar el retraso del puntero en el modo tableta gráfica (libinput suaviza
por defecto las tabletas que no son Wacom). Después hay que cerrar y volver a abrir la sesión:

```bash
sudo mkdir -p /etc/libinput && sudo cp libinput/local-overrides.quirks /etc/libinput/
```

## Uso

Comprueba que se detecta la tableta:

```bash
python3 -m repaper list
```

Muestra los eventos en la terminal y guarda una captura en bruto:

```bash
python3 -m repaper sniff --raw captura.bin
```

Usa la tableta como tableta gráfica del sistema: el lápiz mueve el puntero y al tocar hace
clic, en cualquier programa. `--rotate` indica cuántos grados está girada en sentido horario
(270 = en horizontal con el cable USB a la izquierda). Ctrl+C para salir:

```bash
python3 -m repaper tablet --rotate 270
```

En este modo los dos botones de la tableta mandan atajos de teclado: el 1, F9 (pone y quita la
goma en la aplicación Pizarra) y el 2, Ctrl+Z (deshacer en cualquier programa). Se cambian así:

```bash
python3 -m repaper tablet --rotate 270 --boton1 ctrl+z --boton2 ctrl+shift+z
```

Abre la app de dibujo (admite el mismo `--rotate`):

```bash
python3 -m repaper draw
```

Prueba la app sin tableta, con datos simulados:

```bash
python3 -m repaper draw --demo
```

Atajos de la app de dibujo:
- `c` borra.
- `s` guarda en SVG.
- `r` rota 90°.
- `h` y `v` hacen espejo horizontal y vertical.
- `+` y `-` cambian el grosor.
- `q` sale.
- El botón 1 de la tableta empieza una página nueva.

Si no llega nada:
1. Prueba el otro formato de suscripción (`--fmt new` o `--fmt old`).
2. Prueba con todos los bits de la máscara (`--mask 0xffff`).
3. Elige el dispositivo a mano (`--dev /dev/hidrawN`).
4. Guarda siempre una captura con `--raw`; luego se puede analizar con `python3 -m repaper replay captura.bin`.

## Tests

```bash
python3 -m unittest -v tests/test_protocol.py
```

Hay tests opcionales que comparan esta implementación con la biblioteca oficial de ISKN (`libISKN_APId.so`, del repositorio público ISKN/Pulse). Se activan con `ISKN_LIB=/ruta/libISKN_APId.so`.

## Estado

- [x] Protocolo de bloques (firma, CRC y tabla de tamaños), contrastado con el SDK oficial y con RepaperStudio.
- [x] Transporte HID (`hidraw`) y serie (`ttyACM`).
- [x] Lápiz 2D, 3D y en coma flotante, batería, botones y descripción.
- [x] App de dibujo con exportación a SVG.
- [x] Validación con la tableta real (Slate29, firmware 4.0.25, por USB `hidraw`).
- [x] Modo tableta gráfica del sistema (uinput), con giro.
- [ ] Botones de la tableta como atajos de teclado: hecho, falta probarlo con la tableta.
- [ ] Importar los dibujos guardados en la tableta (modo Repaper Only / SD).
- [ ] Presión del lápiz.
- [ ] Bluetooth LE.
