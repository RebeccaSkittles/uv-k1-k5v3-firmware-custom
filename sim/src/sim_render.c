#include <SDL.h>
#include <stdint.h>

#include "sim.h"

#define LCD_W 128
#define LCD_H 64

void SIM_RenderFrame(SDL_Renderer *renderer)
{
    static SDL_Texture *texture;
    static uint32_t     pixels[LCD_W * LCD_H];

    if (texture == NULL)
    {
        texture = SDL_CreateTexture(renderer,
                                    SDL_PIXELFORMAT_ARGB8888,
                                    SDL_TEXTUREACCESS_STREAMING,
                                    LCD_W, LCD_H);
        SDL_SetTextureScaleMode(texture, SDL_ScaleModeNearest);
    }

    SIM_LCD_GetPixels(pixels);
    SDL_UpdateTexture(texture, NULL, pixels, LCD_W * (int)sizeof(uint32_t));

    SDL_SetRenderDrawColor(renderer, 10, 13, 16, 255);
    SDL_RenderClear(renderer);

    /* Bezel around the LCD. */
    SDL_SetRenderDrawColor(renderer, 42, 48, 44, 255);
    SDL_FRect bezel = { 56.0f, 40.0f, 528.0f, 272.0f };
    SDL_RenderFillRectF(renderer, &bezel);

    SDL_SetRenderDrawColor(renderer, 18, 24, 20, 255);
    SDL_FRect glass = { 64.0f, 48.0f, 512.0f, 256.0f };
    SDL_RenderFillRectF(renderer, &glass);

    SDL_FRect dest = { 64.0f, 48.0f, 512.0f, 256.0f };
    SDL_RenderCopyF(renderer, texture, NULL, &dest);

    /* Tiny power LED while the backlight is on. */
    SDL_SetRenderDrawColor(renderer, sim_backlight_on ? 80 : 30,
                           sim_backlight_on ? 220 : 45,
                           sim_backlight_on ? 120 : 38, 255);
    SDL_FRect led = { 604.0f, 330.0f, 6.0f, 6.0f };
    SDL_RenderFillRectF(renderer, &led);
}

bool SIM_SaveScreenshot(const char *path)
{
    static uint32_t pixels[LCD_W * LCD_H];
    SIM_LCD_GetPixels(pixels);

    SDL_Surface *surface = SDL_CreateRGBSurfaceWithFormatFrom(
        pixels, LCD_W, LCD_H, 32, LCD_W * 4, SDL_PIXELFORMAT_ARGB8888);
    if (surface == NULL)
        return false;

    const bool ok = SDL_SaveBMP(surface, path) == 0;
    SDL_FreeSurface(surface);
    return ok;
}
