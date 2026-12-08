#include <pthread.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>
#include <stdio.h>

#include "py32f0xx.h"
#include "driver/backlight.h"
#include "driver/gpio.h"
#include "driver/keyboard.h"
#include "driver/system.h"
#include "driver/systick.h"
#include "board.h"
#include "settings.h"
#include "misc.h"

#include "sim.h"

GPIO_TypeDef sim_GPIOA;
GPIO_TypeDef sim_GPIOB;
GPIO_TypeDef sim_GPIOC;
GPIO_TypeDef sim_GPIOF;

volatile bool    sim_ptt_pressed;
volatile bool    sim_audio_path_on;
volatile bool    sim_flashlight_on;
volatile uint8_t sim_backlight_level;
volatile bool    sim_backlight_on;

static volatile KEY_Code_t s_key = KEY_INVALID;

void SIM_SetKey(int key)
{
    s_key = (KEY_Code_t)key;
}

int SIM_GetKey(void)
{
    return (int)s_key;
}

/* ------------------------------------------------------------------ */
/* SysTick                                                            */
/* ------------------------------------------------------------------ */

extern void SysTick_Handler(void);

static void *tick_thread(void *arg)
{
    (void)arg;
    struct timespec next;
    clock_gettime(CLOCK_MONOTONIC, &next);

    for (;;)
    {
        next.tv_nsec += 10 * 1000 * 1000; /* 10 ms */
        while (next.tv_nsec >= 1000000000L)
        {
            next.tv_nsec -= 1000000000L;
            next.tv_sec++;
        }

        /* Sleep until the absolute deadline; macOS has no clock_nanosleep. */
        struct timespec now;
        clock_gettime(CLOCK_MONOTONIC, &now);
        long long delay_ns = (long long)(next.tv_sec - now.tv_sec) * 1000000000LL +
                             (next.tv_nsec - now.tv_nsec);
        if (delay_ns < 0)
            delay_ns = 0;
        struct timespec req = {
            .tv_sec = (time_t)(delay_ns / 1000000000LL),
            .tv_nsec = (long)(delay_ns % 1000000000LL),
        };
        nanosleep(&req, NULL);

        SysTick_Handler();
    }
    return NULL;
}

void SYSTICK_Init(void)
{
    static bool started;
    if (started)
        return;
    started = true;

    pthread_t thread;
    pthread_create(&thread, NULL, tick_thread, NULL);
    pthread_detach(thread);
}

void SYSTICK_DelayUs(uint32_t Delay)
{
    if (Delay == 0)
        return;

    struct timespec req = {
        .tv_sec = Delay / 1000000u,
        .tv_nsec = (long)(Delay % 1000000u) * 1000L,
    };
    nanosleep(&req, NULL);
}

void SYSTEM_DelayMs(uint32_t Delay)
{
    SYSTICK_DelayUs(Delay * 1000u);
}

void SYSTEM_ConfigureClocks(void)
{
}

/* ------------------------------------------------------------------ */
/* Board                                                              */
/* ------------------------------------------------------------------ */

void BOARD_Init(void)
{
}

void BOARD_FLASH_Init(void)
{
}

void BOARD_GPIO_Init(void)
{
}

void BOARD_ADC_Init(void)
{
}

void BOARD_ADC_GetBatteryInfo(uint16_t *pVoltage, uint16_t *pCurrent)
{
    /* 2180 / 2000 * 760 ~= 8.28 V, a healthy fully charged pack. */
    static uint16_t wobble;
    wobble = (uint16_t)((wobble + 7u) % 21u);
    *pVoltage = (uint16_t)(2170u + wobble);
    *pCurrent = 0;
}

void SIM_NVIC_SystemReset(void)
{
    fflush(stdout);
    fprintf(stderr, "[sim] firmware requested a system reset - exiting\n");
    _exit(0);
}

/* ------------------------------------------------------------------ */
/* GPIO                                                               */
/* ------------------------------------------------------------------ */

void GPIO_SetOutputPin(uint32_t Pin)
{
    switch (Pin)
    {
        case GPIO_PIN_AUDIO_PATH:    sim_audio_path_on = true; break;
        case GPIO_PIN_BACKLIGHT:     break;
        case GPIO_PIN_FLASHLIGHT:    sim_flashlight_on = true; break;
        default: break;
    }
}

void GPIO_ResetOutputPin(uint32_t Pin)
{
    switch (Pin)
    {
        case GPIO_PIN_AUDIO_PATH:    sim_audio_path_on = false; break;
        case GPIO_PIN_BACKLIGHT:     break;
        case GPIO_PIN_FLASHLIGHT:    sim_flashlight_on = false; break;
        default: break;
    }
}

void GPIO_TogglePin(uint32_t Pin)
{
    if (Pin == GPIO_PIN_FLASHLIGHT)
        sim_flashlight_on = !sim_flashlight_on;
}

bool GPIO_IsInputPinSet(uint32_t Pin)
{
    if (Pin == GPIO_PIN_PTT)
        return !sim_ptt_pressed; /* active low, pulled up when released */
    return true;
}

bool GPIO_IsOutputPinSet(uint32_t Pin)
{
    switch (Pin)
    {
        case GPIO_PIN_AUDIO_PATH: return sim_audio_path_on;
        case GPIO_PIN_FLASHLIGHT: return sim_flashlight_on;
        default: return false;
    }
}

bool GPIO_IsPttPressed(void)
{
    return sim_ptt_pressed;
}

void GPIO_EnableAudioPath(void)
{
    sim_audio_path_on = true;
}

void GPIO_DisableAudioPath(void)
{
    sim_audio_path_on = false;
}

void GPIO_TurnOnBacklight(void)
{
    sim_backlight_level = 255;
    sim_backlight_on = true;
}

void GPIO_TurnOffBacklight(void)
{
    sim_backlight_level = 0;
    sim_backlight_on = false;
}

/* ------------------------------------------------------------------ */
/* Backlight                                                          */
/* ------------------------------------------------------------------ */

uint16_t gBacklightCountdown_500ms = 0;
uint8_t gBacklightBrightness = 0;

#ifdef ENABLE_FEAT_F4HWN
const uint8_t value[11] = { 0, 8, 16, 24, 32, 48, 72, 104, 150, 200, 255 };
#endif

static bool    backlightOn;
static uint8_t currentIndex;
static int16_t currentBrightness;
static int16_t targetBrightness;
static int16_t fadeStep;
static bool    gUpdateBacklight;
static bool    startupSoundPlayed;

void BACKLIGHT_InitHardware(void)
{
    sim_backlight_level = 0;
}

void BACKLIGHT_SetBrightness(uint8_t brightness)
{
    if (brightness > 10)
        brightness = 10;
    if (brightness == currentIndex)
        return;

    currentIndex = brightness;
    targetBrightness = value[brightness];

    int16_t diff = targetBrightness - currentBrightness;
    if (diff == 0)
    {
        gUpdateBacklight = false;
        return;
    }

    fadeStep = diff > 0 ? -(-diff >> 4) : diff >> 4;
    gUpdateBacklight = true;
}

static void BACKLIGHT_Apply(void)
{
    sim_backlight_level = (uint8_t)currentBrightness;
    sim_backlight_on = currentBrightness > 0;
}

void BACKLIGHT_Update(void)
{
    if (!gUpdateBacklight)
        return;

    currentBrightness += fadeStep;
    if ((fadeStep > 0 && currentBrightness >= targetBrightness) ||
        (fadeStep < 0 && currentBrightness <= targetBrightness))
    {
        currentBrightness = targetBrightness;
        gUpdateBacklight = false;
    }
    BACKLIGHT_Apply();
}

void BACKLIGHT_UpdateTickless(void)
{
    int guard = 0;
    while (gUpdateBacklight && guard++ < 100)
    {
        BACKLIGHT_Update();
        SYSTEM_DelayMs(10);
    }
}

void BACKLIGHT_TurnOn(void)
{
    gBacklightBrightnessOld = BACKLIGHT_GetBrightness();

    if (gEeprom.BACKLIGHT_TIME == 0)
    {
        BACKLIGHT_TurnOff();
        return;
    }

    backlightOn = true;
    BACKLIGHT_SetBrightness(gEeprom.BACKLIGHT_MAX);
    BACKLIGHT_UpdateTickless();

    if (!startupSoundPlayed)
    {
        startupSoundPlayed = true;
    }

    switch (gEeprom.BACKLIGHT_TIME)
    {
        default:
        case 1 ... 60:
            gBacklightCountdown_500ms = (uint16_t)(1 + (gEeprom.BACKLIGHT_TIME * 5) * 2);
            break;
        case 61:
            gBacklightCountdown_500ms = 0;
            break;
    }
}

void BACKLIGHT_TurnOff(void)
{
    BACKLIGHT_SetBrightness(gEeprom.BACKLIGHT_MIN);
    BACKLIGHT_UpdateTickless();
    gBacklightCountdown_500ms = 0;
    backlightOn = false;
}

bool BACKLIGHT_IsOn(void)
{
    return backlightOn;
}

uint8_t BACKLIGHT_GetBrightness(void)
{
    return currentIndex;
}
