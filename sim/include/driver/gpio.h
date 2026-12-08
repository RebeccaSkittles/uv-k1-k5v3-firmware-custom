/*
 * Host-side replacement for App/driver/gpio.h.
 *
 * The firmware's pin encoding packs a 32-bit port address into a u32, which
 * cannot work on a 64-bit host. Only the small set of pins the resident UI
 * actually uses is modelled here.
 */
#ifndef DRIVER_GPIO_H
#define DRIVER_GPIO_H

#include <stdbool.h>
#include <stdint.h>

enum SIM_GPIO_PIN
{
    GPIO_PIN_PTT        = 1,
    GPIO_PIN_BACKLIGHT  = 2,
    GPIO_PIN_FLASHLIGHT = 3,
    GPIO_PIN_AUDIO_PATH = 4,
};

void GPIO_SetOutputPin(uint32_t Pin);
void GPIO_ResetOutputPin(uint32_t Pin);
void GPIO_TogglePin(uint32_t Pin);
bool GPIO_IsInputPinSet(uint32_t Pin);
bool GPIO_IsOutputPinSet(uint32_t Pin);

bool GPIO_IsPttPressed(void);

void GPIO_EnableAudioPath(void);
void GPIO_DisableAudioPath(void);
void GPIO_TurnOnBacklight(void);
void GPIO_TurnOffBacklight(void);

#endif
