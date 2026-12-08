/*
 * Host-side replacement for the PY32F071 CMSIS device header.
 *
 * The simulator compiles the real App/ UI code natively. Only the handful of
 * core symbols that code touches directly are provided here.
 */
#ifndef SIM_PY32F0XX_H
#define SIM_PY32F0XX_H

#include <stdbool.h>
#include <stdint.h>

#define SystemCoreClock 48000000u

typedef struct
{
    volatile uint32_t DATA;
} GPIO_TypeDef;

extern GPIO_TypeDef sim_GPIOA;
extern GPIO_TypeDef sim_GPIOB;
extern GPIO_TypeDef sim_GPIOC;
extern GPIO_TypeDef sim_GPIOF;

#define GPIOA (&sim_GPIOA)
#define GPIOB (&sim_GPIOB)
#define GPIOC (&sim_GPIOC)
#define GPIOF (&sim_GPIOF)

#define GPIO_PIN_0  (1u << 0)
#define GPIO_PIN_1  (1u << 1)
#define GPIO_PIN_2  (1u << 2)
#define GPIO_PIN_3  (1u << 3)
#define GPIO_PIN_4  (1u << 4)
#define GPIO_PIN_5  (1u << 5)
#define GPIO_PIN_6  (1u << 6)
#define GPIO_PIN_7  (1u << 7)
#define GPIO_PIN_8  (1u << 8)
#define GPIO_PIN_9  (1u << 9)
#define GPIO_PIN_10 (1u << 10)
#define GPIO_PIN_11 (1u << 11)
#define GPIO_PIN_12 (1u << 12)
#define GPIO_PIN_13 (1u << 13)
#define GPIO_PIN_14 (1u << 14)
#define GPIO_PIN_15 (1u << 15)

/* Only used by the non-F4HWN PTT path in the real firmware. */
#define GPIOC_PIN_PTT GPIO_PIN_10

static inline bool GPIO_CheckBit(volatile uint32_t *reg, uint32_t pin)
{
    return (*reg & pin) != 0u;
}

typedef enum
{
    SysTick_IRQn = -1,
} IRQn_Type;

#define NVIC_EnableIRQ(irq)  ((void)(irq))
#define NVIC_DisableIRQ(irq) ((void)(irq))
#define NVIC_SetPriority(irq, prio) ((void)(irq), (void)(prio))

void SIM_NVIC_SystemReset(void);
#define NVIC_SystemReset() SIM_NVIC_SystemReset()

#define __disable_irq() ((void)0)
#define __enable_irq()  ((void)0)
#define __NOP()         ((void)0)
#define __WFI()         ((void)0)
#define __DSB()         ((void)0)
#define __ISB()         ((void)0)

#ifndef __COMPILER_BARRIER
#define __COMPILER_BARRIER() __asm__ __volatile__("" ::: "memory")
#endif

#endif
