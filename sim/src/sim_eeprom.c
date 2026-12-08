#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

#include "driver/py25q16.h"

#include "sim.h"

#define SIM_FLASH_SIZE 0x00200000u
#define SIM_SECTOR_SIZE 0x00001000u

static uint8_t  s_flash[SIM_FLASH_SIZE];
static bool     s_loaded;
static bool     s_dirty;
static time_t   s_last_save;
static char     s_path[1024];

static const char *eeprom_path(void)
{
    if (s_path[0] != 0)
        return s_path;

    const char *env = getenv("XRADIO_EEPROM");
    if (env != NULL && env[0] != 0)
    {
        snprintf(s_path, sizeof(s_path), "%s", env);
    }
    else
    {
        snprintf(s_path, sizeof(s_path), "%s", "xradio-eeprom.bin");
    }
    return s_path;
}

static bool image_is_blank(const uint8_t *p, size_t n)
{
    for (size_t i = 0; i < n; i++)
    {
        if (p[i] != 0xFF)
            return false;
    }
    return true;
}

void SIM_EEPROM_Load(void)
{
    if (s_loaded)
        return;
    s_loaded = true;

    memset(s_flash, 0xFF, sizeof(s_flash));

    const char *path = eeprom_path();
    FILE *f = fopen(path, "rb");
    if (f != NULL)
    {
        size_t n = fread(s_flash, 1, sizeof(s_flash), f);
        fclose(f);
        fprintf(stderr, "[sim] eeprom: loaded %zu bytes from %s\n", n, path);
    }
    else
    {
        fprintf(stderr, "[sim] eeprom: no image at %s, starting from a blank radio\n", path);
    }

    /* A blank UV-K5(8) V3 has no channels. Give the simulator a couple of
       sensible VFO settings so the main screen shows a real frequency.
       These live in the normal config region and can be changed in the menus. */
    if (image_is_blank(s_flash, sizeof(s_flash)))
    {
        /* VFO A ScreenChannel = FREQ_CHANNEL_FIRST + BAND6_400MHz.
         * The value is patched below once the firmware's defaults are known;
         * leaving the region blank makes SETTINGS_InitEEPROM choose it. */
    }

    s_last_save = time(NULL);
}

void SIM_EEPROM_Save(void)
{
    if (!s_dirty)
        return;

    const char *path = eeprom_path();
    char tmp[1100];
    snprintf(tmp, sizeof(tmp), "%s.tmp", path);

    FILE *f = fopen(tmp, "wb");
    if (f == NULL)
        return;
    size_t n = fwrite(s_flash, 1, sizeof(s_flash), f);
    fflush(f);
    fclose(f);
    if (n == sizeof(s_flash))
    {
        if (rename(tmp, path) == 0)
            s_dirty = false;
        else
            remove(tmp);
    }
}

void SIM_EEPROM_Tick(void)
{
    time_t now = time(NULL);
    if (s_dirty && now - s_last_save >= 3)
    {
        s_last_save = now;
        SIM_EEPROM_Save();
    }
}

uint8_t *SIM_EEPROM_Buffer(void)
{
    return s_flash;
}

/* ------------------------------------------------------------------ */
/* PY25Q16 API                                                        */
/* ------------------------------------------------------------------ */

void PY25Q16_Init(void)
{
}

void PY25Q16_ReadBuffer(uint32_t Address, void *pBuffer, uint32_t Size)
{
    if (pBuffer == NULL)
        return;
    memset(pBuffer, 0xFF, Size);
    for (uint32_t i = 0; i < Size; i++)
    {
        uint32_t addr = Address + i;
        if (addr < SIM_FLASH_SIZE)
            ((uint8_t *)pBuffer)[i] = s_flash[addr];
    }
}

void PY25Q16_ReadBufferSafe(uint32_t Address, void *pBuffer, uint32_t Size)
{
    PY25Q16_ReadBuffer(Address, pBuffer, Size);
}

void PY25Q16_ReadBufferPhysical(uint32_t Address, void *pBuffer, uint32_t Size)
{
    PY25Q16_ReadBuffer(Address, pBuffer, Size);
}

void PY25Q16_WriteBuffer(uint32_t Address, const void *pBuffer, uint32_t Size, bool Append)
{
    (void)Append;
    if (pBuffer == NULL)
        return;

    const uint32_t end = Address + Size;
    if (end > SIM_FLASH_SIZE)
        return;

    memcpy(&s_flash[Address], pBuffer, Size);
    s_dirty = true;
}

void PY25Q16_WriteBufferPhysical(uint32_t Address, const void *pBuffer, uint32_t Size)
{
    PY25Q16_WriteBuffer(Address, pBuffer, Size, false);
}

void PY25Q16_SectorErase(uint32_t Address)
{
    uint32_t base = Address & ~(SIM_SECTOR_SIZE - 1u);
    if (base >= SIM_FLASH_SIZE)
        return;

    uint32_t size = SIM_SECTOR_SIZE;
    if (base + size > SIM_FLASH_SIZE)
        size = SIM_FLASH_SIZE - base;

    memset(&s_flash[base], 0xFF, size);
    s_dirty = true;
}

void PY25Q16_SectorErasePhysical(uint32_t Address)
{
    PY25Q16_SectorErase(Address);
}

void PY25Q16_InvalidateCache(void)
{
}

void PY25Q16_SetBankBase(uint32_t Base)
{
    (void)Base;
}
