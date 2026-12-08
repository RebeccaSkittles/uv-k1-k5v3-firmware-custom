#include <SDL.h>
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "sim.h"

#define SIM_AUDIO_RATE 48000
#define SIM_AUDIO_MAX_TONES 8

typedef struct
{
    double   phase;
    double   phase_inc;
    int64_t  remaining;
    int64_t  total;
    float    amplitude;
} SimTone;

static SDL_AudioDeviceID s_device;
static SimTone           s_tones[SIM_AUDIO_MAX_TONES];

static void audio_callback(void *userdata, Uint8 *stream, int len)
{
    (void)userdata;
    int16_t *out = (int16_t *)stream;
    const int samples = len / (int)sizeof(int16_t);

    for (int i = 0; i < samples; i++)
    {
        float mix = 0.0f;

        for (int t = 0; t < SIM_AUDIO_MAX_TONES; t++)
        {
            SimTone *tone = &s_tones[t];
            if (tone->remaining <= 0)
                continue;

            const int64_t done = tone->total - tone->remaining;
            float env = 1.0f;

            const int64_t attack = SIM_AUDIO_RATE * 3 / 1000;  /* 3 ms */
            const int64_t release = SIM_AUDIO_RATE * 6 / 1000; /* 6 ms */
            if (done < attack)
                env = (float)done / (float)attack;
            if (tone->remaining < release)
                env = fminf(env, (float)tone->remaining / (float)release);

            mix += (float)sin(tone->phase) * tone->amplitude * env;

            tone->phase += tone->phase_inc;
            if (tone->phase >= 2.0 * M_PI)
                tone->phase -= 2.0 * M_PI;
            tone->remaining--;
        }

        if (mix > 1.0f)
            mix = 1.0f;
        if (mix < -1.0f)
            mix = -1.0f;

        out[i] = (int16_t)(mix * 32767.0f);
    }
}

bool SIM_AudioInit(void)
{
    if (SDL_InitSubSystem(SDL_INIT_AUDIO) < 0)
        return false;

    SDL_AudioSpec want;
    SDL_zero(want);
    want.freq = SIM_AUDIO_RATE;
    want.format = AUDIO_S16SYS;
    want.channels = 1;
    want.samples = 512;
    want.callback = audio_callback;

    SDL_AudioSpec have;
    s_device = SDL_OpenAudioDevice(NULL, 0, &want, &have, 0);
    if (s_device == 0)
        return false;

    SDL_PauseAudioDevice(s_device, 0);
    return true;
}

void SIM_AudioShutdown(void)
{
    if (s_device != 0)
    {
        SDL_CloseAudioDevice(s_device);
        s_device = 0;
    }
}

void SIM_Tone(uint16_t hz, uint16_t ms, uint8_t amplitude)
{
    if (s_device == 0 || hz == 0 || ms == 0)
        return;

    if (amplitude > 100)
        amplitude = 100;

    SDL_LockAudioDevice(s_device);

    if (getenv("XRADIO_SIM_AUDIO_LOG") != NULL)
        fprintf(stderr, "[audio] tone %u Hz, %u ms, amp %u\n", hz, ms, amplitude);

    int slot = -1;
    for (int i = 0; i < SIM_AUDIO_MAX_TONES; i++)
    {
        if (s_tones[i].remaining <= 0)
        {
            slot = i;
            break;
        }
    }
    if (slot < 0)
        slot = 0;

    SimTone *tone = &s_tones[slot];
    tone->phase = 0.0;
    tone->phase_inc = 2.0 * M_PI * (double)hz / (double)SIM_AUDIO_RATE;
    tone->total = (int64_t)SIM_AUDIO_RATE * ms / 1000;
    tone->remaining = tone->total;
    tone->amplitude = (float)amplitude / 100.0f * 0.35f;

    SDL_UnlockAudioDevice(s_device);
}

void SIM_AudioTick(void)
{
}
