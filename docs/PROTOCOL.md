# Protocolo ISKN Repaper / Slate — notas de ingeniería inversa

Estado: **reconstruido de forma estática** a partir de dos binarios. Falta validarlo con la tableta real.

## Fuentes

| Fuente | Qué aporta |
|---|---|
| `RepaperStudio.exe` (Windows, C++/Qt 5.x, MinGW 32 bits) | Transporte HID, tabla completa de tipos de bloque y lógica de suscripción |
| SDK oficial **ISKN_API** (2015), incluido en [github.com/ISKN/Pulse](https://github.com/ISKN/Pulse) (`Pulse/src/Slate/ISKN_API/x64_Linux_GCC`) | Cabeceras con las estructuras de los eventos. La biblioteca de depuración `libISKN_APId.so` conserva los nombres internos de las funciones (`BlockManager::DecodeBlock`, `crc16_ccitt`…) |

## Transporte USB

* **VID `0x2C87`, PID `0x0001`.** RepaperStudio llama a `hid_enumerate(0x2C87, 1)` en `0x575018` (hidapi, enlazado de forma estática).
* **HID**, informes de **64 bytes**. Funciones `SlateHID::sendData` (`0x57C2B0`) y `SlateHIDReader` (`0x5A6C20`).
  * Salida: `0x04` (Report ID) + 63 bytes de datos, con relleno de ceros. Lo que pasa de 63 bytes se trocea en varios informes.
  * Entrada: `hid_read` de 64 bytes; se descarta el primer byte (Report ID) y los 63 restantes se concatenan en un flujo continuo.
* **Serie CDC-ACM** (`/dev/ttyACM*`): es lo que usa el SDK antiguo en Linux (`IUSBLayer`, modo raw). El flujo de bloques es el mismo.
* **Bluetooth LE**: servicio `0x5454` (UUID `00005454-0000-1000-8000-00805f9b34fb`). Aún no implementado.

## Formato de bloque (en ambos sentidos)

```
B3 A5 E1 | tipo:u8 | datos[N(tipo)] | crc16:u16 LE
```

* El CRC es **CRC-16/CCITT-XMODEM** (polinomio 0x1021, valor inicial 0, sin reflejar) y se calcula **solo sobre los datos**.
* `N` es fijo para cada tipo. La tabla está en `RepaperStudio.exe:0x647A40` y la del SDK en `BlockManager::InitDataBlockSize`.
* Si llega un tipo desconocido, el receptor descarta y vuelve a buscar la firma.

Comprobado (comparando bytes, sin ejecutar nada) que la tabla CRC del SDK, la de RepaperStudio y la nuestra son idénticas, y que la tabla de tamaños coincide.

## Ordenador → tableta

| Tipo | Datos | Significado |
|---|---|---|
| `0x34` | `u8 req` | REQUEST: 1 estado, 2 descripción, 3 estado de objeto, 4 pen2D, 5 pen3D, 6 objeto 3D, 7 acelerómetro, 9 disco, 10 directorio, 11 página nueva |
| `0x33` | `u16 máscara` | SUBSCRIBE, firmware antiguo |
| `0x3D` | `u64 máscara` | SUBSCRIBE, firmware nuevo (ver abajo) |

Bits de la máscara: 0 estado, 1 eventos software, 2 pen2D, 3 pen3D, 4 objeto 3D, 5 acelerómetro, 6 hardware, 7 disco, 8 error.
Al conectar, RepaperStudio manda **`0xC3`** (`CoreSlateController::sendSubscribeCommandToTheDiscoveredSlate`, `0x4C788D`). Los bits del lápiz los activa después.

Criterio para elegir `0x3D` (`0x565430`), siendo `fw[]` los bytes de la versión de firmware:
- Se usa si `fw[0] > 6 && fw[2] > 4`.
- También si `3 <= fw[0] <= 6 && fw[2] > 0x18`.
- En cualquier otro caso se usa `0x33`.

## Tableta → ordenador

El despachador de bloques entrantes está en `0x55D3B0` (tabla de saltos en `0x1803D40`).

| Tipo | Tamaño | Contenido |
|---|---|---|
| `0x01` | 2 | batería %, cargando |
| `0x02` | 36 | `u16` ancho, alto, ancho de la zona activa, alto de la zona activa, izquierda, arriba · nombre[20] · firmware[4] |
| `0x03` | 2 | objectID, tipo (1 entra, 2 sale, 3 handshake cada segundo) |
| `0x04` | 9 | Pen2D: `s16` X, Y, Rx, Ry · `u8` contacto |
| `0x05` | 13 | Pen3D: `s16` X, Y, Z, ZPaper, Rx, Ry · `u8` contacto (Repaper invierte Z si es > 0) |
| `0x06` | 10 | Objeto 3D: `s16` X, Y, Z, Rx, Ry |
| `0x07` | 13 | Acelerómetro: `f32` Ax, Ay, Az · `u8` |
| `0x08` | 1 | Hardware (tabla de saltos en `0x1803ED8`): 2 y 3 pulsación corta de los botones 1 y 2, 4 y 5 pulsación larga, 6 y 7 tarjeta SD, `0x0A`–`0x0E` se aprieta un botón (1 a 5), `0x0F`–`0x13` se suelta. En el SDK de 2015 (Slate original), 4 y 5 eran la SD |
| `0x09` | 7 | Disco: `u8` estado, `u32` espacio libre, `u16` número de ficheros |
| `0x0D` | 5 | Error: `u8` código, `s32` parámetro |
| `0x11` | 13 | **Pen2D en coma flotante** (Repaper): `f32` X, Y · `s16` Rx, Ry · `u8` contacto |
| resto | ver `protocol.py` | Pendientes de identificar (`0x0F`, `0x13`, `0x14`, `0x2D`–`0x3C`, `0x60`–`0x66`) |

**Unidades.** Coordenada en mm = valor crudo × escala. La escala es 0,01 si el ancho de la tableta es > 9999 y 0,1 en caso contrario (`EventDescription::computeScalingFactor`).

## Pendiente (necesita la tableta)

1. Confirmar qué interfaz expone Linux (`hidraw`, `ttyACM` o ambas) y si los informes HID llevan Report ID.
2. Confirmar qué formato de suscripción acepta el firmware y qué bit activa los bloques `0x11`.
3. Identificar los bloques nuevos: los ficheros de la SD (Repaper Only) y la presión (`pen3DPressure`).
4. Bluetooth LE.
