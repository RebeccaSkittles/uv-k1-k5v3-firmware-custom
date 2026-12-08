#include <stdbool.h>
#include <stdint.h>

#include "driver/keyboard.h"

#include "sim.h"

KEY_Code_t gKeyReading0 = KEY_INVALID;
KEY_Code_t gKeyReading1 = KEY_INVALID;
uint16_t   gDebounceCounter = 0;
bool       gWasFKeyPressed = false;

KEY_Code_t KEYBOARD_Poll(void)
{
    return (KEY_Code_t)SIM_GetKey();
}

KEY_Code_t KEYBOARD_GetKey(void)
{
    KEY_Code_t key = KEYBOARD_Poll();
    if (key == KEY_INVALID && sim_ptt_pressed)
        key = KEY_PTT;
    return key;
}

void HideFKeyIcon(void)
{
    gWasFKeyPressed = false;
}
