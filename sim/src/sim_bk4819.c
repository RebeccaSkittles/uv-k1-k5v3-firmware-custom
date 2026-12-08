#include <stdint.h>

#include "driver/bk4819.h"
#include "driver/system.h"

#include "sim.h"

static uint16_t s_regs[0x100];

bool gRxIdleMode;

void BK4819_Init(void)
{
}

uint16_t BK4819_ReadRegister(BK4819_REGISTER_t Register)
{
    return s_regs[(uint8_t)Register];
}

void BK4819_WriteRegister(BK4819_REGISTER_t Register, uint16_t Data)
{
    s_regs[(uint8_t)Register] = Data;
}

void BK4819_SetRegValue(RegisterSpec s, uint16_t v)
{
    (void)s;
    (void)v;
}

void BK4819_WriteU8(uint8_t Data)
{
    (void)Data;
}

void BK4819_WriteU16(uint16_t Data)
{
    (void)Data;
}

void BK4819_SetAGC(bool enable) { (void)enable; }
void BK4819_InitAGC(bool amModulation) { (void)amModulation; }
void BK4819_ToggleGpioOut(BK4819_GPIO_PIN_t Pin, bool bSet) { (void)Pin; (void)bSet; }
bool BK4819_IsGpioOutSet(BK4819_GPIO_PIN_t Pin) { (void)Pin; return false; }
void BK4819_SetCDCSSCodeWord(uint32_t CodeWord) { (void)CodeWord; }
void BK4819_SetCTCSSFrequency(uint32_t BaudRate) { (void)BaudRate; }
void BK4819_SetTailDetection(const uint32_t freq_10Hz) { (void)freq_10Hz; }
void BK4819_EnableVox(uint16_t Vox1Threshold, uint16_t Vox0Threshold) { (void)Vox1Threshold; (void)Vox0Threshold; }
void BK4819_SetFilterBandwidth(const BK4819_FilterBandwidth_t Bandwidth, const bool weak_no_different) { (void)Bandwidth; (void)weak_no_different; }
void BK4819_SetupPowerAmplifier(const uint8_t bias, const uint32_t frequency) { (void)bias; (void)frequency; }
void BK4819_SetFrequency(uint32_t Frequency) { (void)Frequency; }
void BK4819_SetupSquelch(uint8_t a, uint8_t b, uint8_t c, uint8_t d, uint8_t e, uint8_t f) { (void)a; (void)b; (void)c; (void)d; (void)e; (void)f; }
void BK4819_SetAF(BK4819_AF_Type_t AF) { (void)AF; }
void BK4819_RX_TurnOn(void) {}
void BK4819_PickRXFilterPathBasedOnFrequency(uint32_t Frequency) { (void)Frequency; }
void BK4819_DisableScramble(void) {}
void BK4819_EnableScramble(uint8_t Type) { (void)Type; }
bool BK4819_CompanderEnabled(void) { return false; }
void BK4819_SetCompander(const unsigned int mode) { (void)mode; }
void BK4819_DisableVox(void) {}
void BK4819_DisableDTMF(void) {}
void BK4819_EnableDTMF(void) {}
void BK4819_PrepareToPlayTone(bool bTuningGainSwitch) { (void)bTuningGainSwitch; }
void BK4819_PlayTone(uint16_t Frequency, bool bTuningGainSwitch) { (void)bTuningGainSwitch; SIM_Tone(Frequency, 100, 70); }
void BK4819_PlayToneRaw(const unsigned int tone_Hz, const unsigned int delay)
{
    SIM_Tone((uint16_t)tone_Hz, (uint16_t)delay, 80);
    SYSTEM_DelayMs(delay);
}
void BK4819_PlaySingleTone(const unsigned int tone_Hz, const unsigned int delay, const unsigned int level, const bool play_speaker)
{
    (void)level;
    if (play_speaker)
        SIM_Tone((uint16_t)tone_Hz, (uint16_t)delay, 80);
    SYSTEM_DelayMs(delay);
}
void BK4819_EnterTxMute(void) {}
void BK4819_ExitTxMute(void) {}
void BK4819_Sleep(void) {}
void BK4819_TurnsOffTones_TurnsOnRX(void) {}
void BK4819_ResetFSK(void) {}
void BK4819_Idle(void) {}
void BK4819_EnterBypass(void) {}
void BK4819_EnterRaw(void) {}
void BK4819_ExitBypass(void) {}
void BK4819_PrepareTransmit(void) {}
void BK4819_TxOn_Beep(void) { SIM_Tone(1000, 40, 50); }
void BK4819_ExitSubAu(void) {}
void BK4819_Conditional_RX_TurnOn_and_GPIO6_Enable(void) {}
void BK4819_EnterDTMF_TX(bool bLocalLoopback) { (void)bLocalLoopback; }
void BK4819_ExitDTMF_TX(bool bKeep) { (void)bKeep; }
void BK4819_EnableTXLink(void) {}
void BK4819_PlayDTMF(char Code) { (void)Code; SIM_Tone(950, 60, 50); }
void BK4819_PlayDTMFString(const char *pString, bool bDelayFirst, uint16_t FirstCodePersistTime, uint16_t HashCodePersistTime, uint16_t CodePersistTime, uint16_t CodeInternalTime)
{
    (void)pString; (void)bDelayFirst; (void)FirstCodePersistTime;
    (void)HashCodePersistTime; (void)CodePersistTime; (void)CodeInternalTime;
}
void BK4819_TransmitTone(bool bLocalLoopback, uint32_t Frequency)
{
    if (bLocalLoopback)
        SIM_Tone((uint16_t)Frequency, 250, 55);
}
void BK4819_GenTail(uint8_t Tail) { (void)Tail; }
void BK4819_PlayCDCSSTail(void) {}
void BK4819_PlayCTCSSTail(void) {}
uint16_t BK4819_GetRSSI(void) { return 0; }
int8_t BK4819_GetRxGain_dB(void) { return 0; }
int16_t BK4819_GetRSSI_dBm(void) { return -120; }
uint8_t BK4819_GetGlitchIndicator(void) { return 0; }
uint8_t BK4819_GetExNoiceIndicator(void) { return 0; }
uint16_t BK4819_GetVoiceAmplitudeOut(void) { return 0; }
uint8_t BK4819_GetAfTxRx(void) { return 0; }
void BK4819_SetRxAudioGain(void) {}
bool BK4819_GetFrequencyScanResult(uint32_t *pFrequency) { (void)pFrequency; return false; }
BK4819_CssScanResult_t BK4819_GetCxCSSScanResult(uint32_t *pCdcssFreq, uint16_t *pCtcssFreq) { (void)pCdcssFreq; (void)pCtcssFreq; return BK4819_CSS_RESULT_NOT_FOUND; }
void BK4819_SetFrequencyScan(bool enable) { (void)enable; }
void BK4819_SetScanFrequency(uint32_t Frequency) { (void)Frequency; }
void BK4819_Disable(void) {}
void BK4819_StopScan(void) {}
uint8_t BK4819_GetDTMF_5TONE_Code(void) { return 0xFF; }
uint8_t BK4819_GetCDCSSCodeType(void) { return 0; }
uint8_t BK4819_GetCTCShift(void) { return 0; }
uint8_t BK4819_GetCTCType(void) { return 0; }
void BK4819_SendFSKData(uint16_t *pData, uint8_t words) { (void)pData; (void)words; }
void BK4819_PrepareFSKReceive(void) {}
void BK4819_PlayRoger(BK4819_FilterBandwidth_t Bandwidth) { (void)Bandwidth; SIM_Tone(880, 50, 35); }
void BK4819_Enable_AfDac_DiscMode_TxDsp(void) {}
void BK4819_GetVoxAmp(uint16_t *pResult) { if (pResult) *pResult = 0; }
void BK4819_SetScrambleFrequencyControlWord(uint32_t Frequency) { (void)Frequency; }
void BK4819_PlayDTMFEx(bool bLocalLoopback, char Code) { if (bLocalLoopback) { (void)Code; SIM_Tone(950, 60, 50); } }
