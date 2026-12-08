#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "driver/st7565.h"
#include "driver/keyboard.h"
#include "misc.h"
#include "settings.h"

#include "sim.h"

uint8_t gStatusLine[LCD_WIDTH];
uint8_t gFrameBuffer[FRAME_LINES][LCD_WIDTH];

/* ------------------------------------------------------------------ */
/* ST7565 API: the UI only needs the framebuffer side on the host.     */
/* ------------------------------------------------------------------ */

void ST7565_Init(void)
{
    memset(gStatusLine, 0, sizeof(gStatusLine));
    memset(gFrameBuffer, 0, sizeof(gFrameBuffer));
}

void ST7565_HardwareReset(void)
{
}

void ST7565_FixInterfGlitch(void)
{
}

void ST7565_SelectColumnAndLine(uint8_t Column, uint8_t Line)
{
    (void)Column;
    (void)Line;
}

void ST7565_WriteByte(uint8_t Value)
{
    (void)Value;
}

void ST7565_DrawLine(const unsigned int Column, const unsigned int Line, const uint8_t *pBitmap, const unsigned int Size)
{
    uint8_t *dest;

    if (Line == 0)
        dest = gStatusLine;
    else if (Line <= FRAME_LINES)
        dest = gFrameBuffer[Line - 1];
    else
        return;

    for (unsigned int i = 0; i < Size; i++)
    {
        const unsigned int x = Column + i;
        if (x >= LCD_WIDTH)
            break;
        dest[x] = pBitmap ? pBitmap[i] : (uint8_t)Size;
    }
}

void ST7565_BlitFullScreen(void)
{
}

void ST7565_BlitLine(unsigned line)
{
    (void)line;
}

void ST7565_BlitStatusLine(void)
{
}

void ST7565_FillScreen(uint8_t Value)
{
    memset(gStatusLine, Value, sizeof(gStatusLine));
    memset(gFrameBuffer, Value, sizeof(gFrameBuffer));
}

void ST7565_ContrastAndInv(void)
{
}

int16_t map(int16_t x, int16_t in_min, int16_t in_max, int16_t out_min, int16_t out_max)
{
    if (in_max == in_min)
        return out_min;
    return (int16_t)((x - in_min) * (out_max - out_min) / (in_max - in_min) + out_min);
}

void ST7565_Gauge(uint8_t line, uint8_t min, uint8_t max, uint8_t value)
{
    if (line >= FRAME_LINES)
        return;

    gFrameBuffer[line][54] = 0x0c;
    gFrameBuffer[line][55] = 0x12;
    gFrameBuffer[line][121] = 0x12;
    gFrameBuffer[line][122] = 0x0c;

    uint8_t filled = (uint8_t)map(value, min, max, 56, 120);
    for (uint8_t i = 56; i <= 120; i++)
        gFrameBuffer[line][i] = (i <= filled) ? 0x2d : 0x21;
}

/* ------------------------------------------------------------------ */
/* Pixel snapshot for the SDL front end                                */
/* ------------------------------------------------------------------ */

void SIM_LCD_GetPixels(uint32_t *out)
{
    if (getenv("XRADIO_SIM_DEBUG_STATUS") != NULL)
    {
        fprintf(stderr, "[sim] status:");
        for (int i = 0; i < 48; i++)
            fprintf(stderr, " %02x", gStatusLine[i]);
        fprintf(stderr, "\n[sim] eeprom: DW=%u XB=%u PTT=%u F=%u\n",
                (unsigned)gEeprom.DUAL_WATCH,
                (unsigned)gEeprom.CROSS_BAND_RX_TX,
                (unsigned)gSetting_set_ptt_session,
                (unsigned)gWasFKeyPressed);
    }
    /* Faintly visible even with the backlight off, so a timeout never looks
       like a frozen simulator. */
    float bright = (float)sim_backlight_level / 255.0f;
    if (bright < 0.30f)
        bright = 0.30f;

    const bool invert = gSetting_set_inv != 0;

    const float litR = 0.78f, litG = 1.00f, litB = 0.82f;
    const float offR = 0.05f, offG = 0.09f, offB = 0.07f;

    const int litRc = (int)(litR * bright * 255.0f);
    const int litGc = (int)(litG * bright * 255.0f);
    const int litBc = (int)(litB * bright * 255.0f);
    const int offRc = (int)(offR * bright * 255.0f);
    const int offGc = (int)(offG * bright * 255.0f);
    const int offBc = (int)(offB * bright * 255.0f);

    const uint32_t litColor = (uint32_t)(0xffu << 24 | (uint32_t)litRc << 16 | (uint32_t)litGc << 8 | (uint32_t)litBc);
    const uint32_t offColor = (uint32_t)(0xffu << 24 | (uint32_t)offRc << 16 | (uint32_t)offGc << 8 | (uint32_t)offBc);

    for (int y = 0; y < LCD_HEIGHT; y++)
    {
        const int page = y >> 3;
        const uint8_t mask = (uint8_t)(1u << (y & 7));
        for (int x = 0; x < LCD_WIDTH; x++)
        {
            const uint8_t byte = (page == 0) ? gStatusLine[x] : gFrameBuffer[page - 1][x];
            bool on = (byte & mask) != 0;
            if (invert)
                on = !on;
            out[y * LCD_WIDTH + x] = on ? litColor : offColor;
        }
    }
}
