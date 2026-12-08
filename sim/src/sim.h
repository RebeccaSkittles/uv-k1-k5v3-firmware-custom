#ifndef XRADIO_SIM_H
#define XRADIO_SIM_H

#include <stdbool.h>
#include <stdint.h>

/* Shared simulator state (sim_hal.c). */
extern volatile bool    sim_ptt_pressed;
extern volatile bool    sim_audio_path_on;
extern volatile bool    sim_flashlight_on;
extern volatile uint8_t sim_backlight_level; /* 0..255, 0 = off */
extern volatile bool    sim_backlight_on;

/* Keyboard injection. int keeps the SDL front end out of the firmware's
   short-enum ABI; sim_stubs.c casts back to KEY_Code_t. */
void SIM_SetKey(int key);
int  SIM_GetKey(void);

/* EEPROM image (sim_eeprom.c). */
void SIM_EEPROM_Load(void);
void SIM_EEPROM_Tick(void);
void SIM_EEPROM_Save(void);
uint8_t *SIM_EEPROM_Buffer(void);

/* LCD pixel snapshot, 128x64 ARGB8888 (sim_lcd.c). */
void SIM_LCD_GetPixels(uint32_t *out);

/* SDL front end (sim_render.c). */
struct SDL_Renderer;
void SIM_RenderFrame(struct SDL_Renderer *renderer);
bool SIM_SaveScreenshot(const char *path);

/* Audio (sim_audio.c). */
bool SIM_AudioInit(void);
void SIM_AudioShutdown(void);
void SIM_Tone(uint16_t hz, uint16_t ms, uint8_t amplitude);
void SIM_AudioTick(void);

#endif
