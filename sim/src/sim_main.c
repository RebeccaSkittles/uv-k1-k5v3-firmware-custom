#include <SDL.h>
#include <pthread.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "sim.h"
#include "driver/keyboard.h"

extern void Main(void);

#define SIM_WINDOW_W 640
#define SIM_WINDOW_H 400

typedef struct
{
    bool     down;
    uint32_t stamp;
    KEY_Code_t code;
} KeyState;

typedef struct
{
    uint32_t   at;
    KEY_Code_t code;
    bool       fired;
} ScriptKey;

static KeyState s_keys[SDL_NUM_SCANCODES];

static int name_to_key(const char *name)
{
    if (name == NULL || name[0] == 0)
        return KEY_INVALID;
    if (strcmp(name, "up") == 0)     return KEY_UP;
    if (strcmp(name, "down") == 0)   return KEY_DOWN;
    if (strcmp(name, "menu") == 0)   return KEY_MENU;
    if (strcmp(name, "enter") == 0)  return KEY_MENU;
    if (strcmp(name, "exit") == 0)   return KEY_EXIT;
    if (strcmp(name, "esc") == 0)    return KEY_EXIT;
    if (strcmp(name, "f") == 0)      return KEY_F;
    if (strcmp(name, "star") == 0)   return KEY_STAR;
    if (strcmp(name, "ptt") == 0)    return KEY_PTT;
    if (name[0] >= '0' && name[0] <= '9' && name[1] == 0)
        return KEY_0 + (name[0] - '0');
    return KEY_INVALID;
}

static void update_injected_key(void)
{
    KEY_Code_t active = KEY_INVALID;
    uint32_t   best = 0;

    const uint32_t now = SDL_GetTicks();
    for (int i = 0; i < SDL_NUM_SCANCODES; i++)
    {
        if (!s_keys[i].down && now - s_keys[i].stamp > 45)
            continue;
        if (s_keys[i].code == KEY_INVALID)
            continue;
        if (s_keys[i].stamp >= best)
        {
            best = s_keys[i].stamp;
            active = s_keys[i].code;
        }
    }
    SIM_SetKey(active);
}

static KEY_Code_t map_key(const SDL_KeyboardEvent *key)
{
    const SDL_Scancode sc = key->keysym.scancode;
    const SDL_Keycode sym = key->keysym.sym;

    switch (sc)
    {
        case SDL_SCANCODE_UP:        return KEY_UP;
        case SDL_SCANCODE_DOWN:      return KEY_DOWN;
        case SDL_SCANCODE_LEFT:      return KEY_UP;
        case SDL_SCANCODE_RIGHT:     return KEY_DOWN;
        case SDL_SCANCODE_RETURN:
        case SDL_SCANCODE_KP_ENTER:  return KEY_MENU;
        case SDL_SCANCODE_M:         return KEY_MENU;
        case SDL_SCANCODE_ESCAPE:
        case SDL_SCANCODE_BACKSPACE: return KEY_EXIT;
        case SDL_SCANCODE_F:         return KEY_F;
        case SDL_SCANCODE_LEFTBRACKET:  return KEY_SIDE1;
        case SDL_SCANCODE_RIGHTBRACKET: return KEY_SIDE2;
        case SDL_SCANCODE_KP_MULTIPLY:  return KEY_STAR;
        case SDL_SCANCODE_0: case SDL_SCANCODE_KP_0: return KEY_0;
        case SDL_SCANCODE_1: case SDL_SCANCODE_KP_1: return KEY_1;
        case SDL_SCANCODE_2: case SDL_SCANCODE_KP_2: return KEY_2;
        case SDL_SCANCODE_3: case SDL_SCANCODE_KP_3: return KEY_3;
        case SDL_SCANCODE_4: case SDL_SCANCODE_KP_4: return KEY_4;
        case SDL_SCANCODE_5: case SDL_SCANCODE_KP_5: return KEY_5;
        case SDL_SCANCODE_6: case SDL_SCANCODE_KP_6: return KEY_6;
        case SDL_SCANCODE_7: case SDL_SCANCODE_KP_7: return KEY_7;
        case SDL_SCANCODE_8: case SDL_SCANCODE_KP_8: return KEY_8;
        case SDL_SCANCODE_9: case SDL_SCANCODE_KP_9: return KEY_9;
        default: break;
    }

    if (sym == SDLK_ASTERISK)
        return KEY_STAR;

    return KEY_INVALID;
}

static void handle_key(const SDL_KeyboardEvent *key)
{
    const SDL_Scancode sc = key->keysym.scancode;

    if (key->repeat)
        return;

    if (sc == SDL_SCANCODE_SPACE)
    {
        sim_ptt_pressed = key->type == SDL_KEYDOWN;
        return;
    }

    /* Simulator-only shortcuts. */
    if (key->type == SDL_KEYDOWN)
    {
        if (sc == SDL_SCANCODE_F1)
        {
            extern uint8_t gSetting_set_inv;
            gSetting_set_inv = !gSetting_set_inv;
            return;
        }
        if (sc == SDL_SCANCODE_F2)
        {
            extern uint16_t gBacklightCountdown_500ms;
            extern void BACKLIGHT_TurnOn(void);
            if (sim_backlight_on)
            {
                sim_backlight_level = 0;
                sim_backlight_on = false;
            }
            else
            {
                gBacklightCountdown_500ms = 0;
                BACKLIGHT_TurnOn();
            }
            return;
        }
        if (sc == SDL_SCANCODE_F12)
        {
            const char *path = getenv("XRADIO_SIM_SHOT");
            if (path == NULL || path[0] == 0 || strchr(path, ':') != NULL)
                path = "/tmp/xradio-lcd.bmp";
            if (SIM_SaveScreenshot(path))
                fprintf(stderr, "[sim] screenshot: %s\n", path);
            return;
        }
    }

    const KEY_Code_t code = map_key(key);
    if (code == KEY_INVALID)
        return;

    if (key->type == SDL_KEYDOWN)
    {
        s_keys[sc].down = true;
        s_keys[sc].code = code;
        s_keys[sc].stamp = SDL_GetTicks();
    }
    else
    {
        s_keys[sc].down = false;
        s_keys[sc].stamp = SDL_GetTicks();
    }
    update_injected_key();
}

static void *firmware_thread(void *arg)
{
    (void)arg;
    Main();
    return NULL;
}

static ScriptKey s_script[32];
static int       s_script_count;

static void parse_script(void)
{
    const char *env = getenv("XRADIO_SIM_KEYS");
    if (env == NULL || env[0] == 0)
        return;

    char buf[1024];
    snprintf(buf, sizeof(buf), "%s", env);

    char *saveptr = NULL;
    for (char *tok = strtok_r(buf, ",", &saveptr);
         tok != NULL && s_script_count < (int)(sizeof(s_script) / sizeof(s_script[0]));
         tok = strtok_r(NULL, ",", &saveptr))
    {
        char *colon = strchr(tok, ':');
        if (colon == NULL)
            continue;
        *colon = '\0';
        const uint32_t at = (uint32_t)strtoul(tok, NULL, 10);
        const int code = name_to_key(colon + 1);
        if (code == KEY_INVALID)
            continue;
        s_script[s_script_count].at = at;
        s_script[s_script_count].code = (KEY_Code_t)code;
        s_script[s_script_count].fired = false;
        s_script_count++;
        fprintf(stderr, "[sim] script key %s at %u ms\n", colon + 1, at);
    }
}

static uint32_t s_shot_at;
static char     s_shot_path[1024];
static bool     s_shot_done;

static void parse_shot(void)
{
    const char *env = getenv("XRADIO_SIM_SHOT");
    if (env == NULL || env[0] == 0)
        return;
    const char *colon = strchr(env, ':');
    if (colon == NULL || colon == env)
        return;

    char timebuf[32];
    size_t n = (size_t)(colon - env);
    if (n >= sizeof(timebuf))
        n = sizeof(timebuf) - 1;
    memcpy(timebuf, env, n);
    timebuf[n] = 0;

    s_shot_at = (uint32_t)strtoul(timebuf, NULL, 10);
    snprintf(s_shot_path, sizeof(s_shot_path), "%s", colon + 1);
    fprintf(stderr, "[sim] screenshot scheduled at %u ms -> %s\n", s_shot_at, s_shot_path);
}

int main(int argc, char **argv)
{
    (void)argc;
    (void)argv;

    SIM_EEPROM_Load();
    parse_script();
    parse_shot();

    SDL_SetHint(SDL_HINT_RENDER_SCALE_QUALITY, "nearest");
    if (SDL_Init(SDL_INIT_VIDEO) < 0)
    {
        fprintf(stderr, "SDL_Init: %s\n", SDL_GetError());
        return 1;
    }

    if (!SIM_AudioInit())
        fprintf(stderr, "[sim] audio unavailable: %s\n", SDL_GetError());

    SDL_Window *window = SDL_CreateWindow("XRadio Simulator - UV-K5(8) V3",
                                          SDL_WINDOWPOS_CENTERED, SDL_WINDOWPOS_CENTERED,
                                          SIM_WINDOW_W, SIM_WINDOW_H,
                                          SDL_WINDOW_ALLOW_HIGHDPI);
    if (window == NULL)
    {
        fprintf(stderr, "SDL_CreateWindow: %s\n", SDL_GetError());
        return 1;
    }

    SDL_Renderer *renderer = SDL_CreateRenderer(window, -1, SDL_RENDERER_ACCELERATED | SDL_RENDERER_PRESENTVSYNC);
    if (renderer == NULL)
        renderer = SDL_CreateRenderer(window, -1, SDL_RENDERER_SOFTWARE);
    if (renderer == NULL)
    {
        fprintf(stderr, "SDL_CreateRenderer: %s\n", SDL_GetError());
        return 1;
    }

    SDL_RenderSetLogicalSize(renderer, SIM_WINDOW_W, SIM_WINDOW_H);

    fprintf(stderr, "[sim] keys: arrows=UP/DOWN  Enter=MENU  Esc=EXIT  F=F  digits=0-9  Space=PTT  F1=invert  F2=backlight\n");

    pthread_t fw;
    pthread_create(&fw, NULL, firmware_thread, NULL);
    pthread_detach(fw);

    bool running = true;
    KEY_Code_t script_key = KEY_INVALID;
    uint32_t   script_release = 0;

    while (running)
    {
        SDL_Event event;
        while (SDL_PollEvent(&event))
        {
            if (event.type == SDL_QUIT)
                running = false;
            else if (event.type == SDL_KEYDOWN || event.type == SDL_KEYUP)
                handle_key(&event.key);
        }

        const uint32_t now = SDL_GetTicks();

        if (script_key != KEY_INVALID && now >= script_release)
        {
            script_key = KEY_INVALID;
            update_injected_key();
        }
        for (int i = 0; i < s_script_count; i++)
        {
            if (!s_script[i].fired && now >= s_script[i].at)
            {
                s_script[i].fired = true;
                script_key = s_script[i].code;
                script_release = now + 90;
                SIM_SetKey(script_key);
                break;
            }
        }

        if (!s_shot_done && s_shot_path[0] != 0 && now >= s_shot_at)
        {
            s_shot_done = true;
            if (SIM_SaveScreenshot(s_shot_path))
                fprintf(stderr, "[sim] screenshot: %s\n", s_shot_path);
        }

        SIM_EEPROM_Tick();
        SIM_RenderFrame(renderer);
        SDL_RenderPresent(renderer);
        SDL_Delay(16);
    }

    SIM_EEPROM_Save();
    SIM_AudioShutdown();
    SDL_DestroyRenderer(renderer);
    SDL_DestroyWindow(window);
    SDL_Quit();
    return 0;
}
