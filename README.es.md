# repaper-linux

[![CI](https://github.com/Guillermo-GJ/repaper-linux/actions/workflows/ci.yml/badge.svg)](https://github.com/Guillermo-GJ/repaper-linux/actions/workflows/ci.yml)

[English](README.md) · **Español**

Cliente libre y controlador de tableta gráfica para las **ISKN Repaper y Slate** en Linux, donde su
aplicación oficial no funciona. Está escrito desde cero a partir de la ingeniería inversa del
protocolo, documentado en [docs/PROTOCOL.md](docs/PROTOCOL.md) (en inglés).

- **Modo tableta gráfica:** el lápiz mueve el puntero y hace clic en cualquier programa, en X11 y
  Wayland.
- **Los botones de la tableta** mandan atajos de teclado, como deshacer.
- **App de dibujo** que exporta a SVG.
- **Herramientas de exploración** para capturar y descifrar lo que manda la tableta.

Es Python 3 sin dependencias. Para tomar apuntes con la tableta está
[Tiza](https://github.com/Guillermo-GJ/tiza), una pizarra que se lleva bien con ella.

## Instalación

```bash
git clone https://github.com/Guillermo-GJ/repaper-linux && cd repaper-linux
```

Copia la regla udev, que permite usar la tableta sin sudo, y recarga las reglas:

```bash
sudo cp udev/70-repaper.rules /etc/udev/rules.d/ && sudo udevadm control --reload && sudo udevadm trigger
```

Después, desconecta y vuelve a conectar la tableta.

Opcional: libinput suaviza las tabletas que no son Wacom y se nota como retraso del puntero. Esto lo
quita, después de cerrar y volver a abrir la sesión:

```bash
sudo mkdir -p /etc/libinput && sudo cp libinput/local-overrides.quirks /etc/libinput/
```

La app de dibujo necesita además Tkinter:

```bash
sudo apt install python3-tk
```

## Uso

Comprueba que se detecta la tableta:

```bash
python3 -m repaper list
```

Úsala como tableta gráfica. `--rotate` indica cuántos grados está girada en sentido horario; 270 es en
horizontal con el cable USB a la izquierda:

```bash
python3 -m repaper tablet --rotate 270
```

En este modo, el botón 1 manda F9 (pone y quita la goma en Tiza) y el botón 2, Ctrl+Z. Se pueden
cambiar, y `none` desactiva uno:

```bash
python3 -m repaper tablet --rotate 270 --button1 ctrl+z --button2 ctrl+shift+z
```

Abre la app de dibujo, o pruébala sin tableta:

```bash
python3 -m repaper draw
```

```bash
python3 -m repaper draw --demo
```

### Si no llega nada

Muestra los eventos y guarda una captura en bruto, que luego se puede descifrar con
`python3 -m repaper replay captura.bin`:

```bash
python3 -m repaper sniff --raw captura.bin
```

Si sigue sin salir nada, prueba el otro formato de suscripción (`--fmt new` o `--fmt old`), todos los
bits de la máscara (`--mask 0xffff`) o un dispositivo concreto (`--dev /dev/hidrawN`).

## Estado

El lápiz, la batería y el modo tableta gráfica están probados con una Slate29 (firmware 4.0.25). Los
botones están hechos, pero **aún no se han probado con la tableta**. Faltan la presión del lápiz, los
dibujos guardados en la tableta y Bluetooth LE.

El [README en inglés](README.md) explica cómo colaborar, y los cambios están en el
[changelog](CHANGELOG.md).

## Licencia

Copyright © 2026 Guillermo-GJ. Publicado con la [Licencia Pública General de GNU v3.0](LICENSE): puedes
usarlo, cambiarlo y compartirlo, siempre que lo que distribuyas siga con la misma licencia.

*Este proyecto no tiene relación con ISKN. Repaper, Slate y Repaper Studio son sus marcas.*
