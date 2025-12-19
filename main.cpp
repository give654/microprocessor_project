#define F_CPU 16000000UL
#include <avr/io.h>
#include <avr/iom128.h>
#include <avr/interrupt.h>
#include <util/delay.h>

#define NULL 0

volatile unsigned long millis_count = 0;

// 심박 측정용 변수
uint16_t smoothed = 0;           // 이동평균 값
uint16_t prev_smoothed = 0;      // 이전 이동평균
uint16_t prev_smoothed2 = 0;     // 2단계 전 이동평균
unsigned long lastTim = 0;
uint8_t risingFlag = 0;          // 상승 후 하강 감지용

// BPM 계산용
unsigned long sampleTime[10] = {0};
uint8_t timeFlag = 0;

// ===== 알람 관련 변수 =====
volatile uint8_t alarm_on = 0;           // 알람 활성화 플래그
volatile unsigned long alarm_start = 0;   // 알람 시작 시간
#define ALARM_DURATION 500                // 알람 지속시간 (ms)

// FND 표시용
void fnd_init() {
    DDRC = 0xFF;
    DDRG = 0x0F;
}


unsigned char fnd_digit[10] ={
    0x3F, 0x06, 0x5B, 0x4F, 0x66,
    0x6D, 0x7D, 0x07, 0x7F, 0x6F
};

unsigned char fnd_select[4] = {
    0x08, 0x04, 0x02, 0x01
};

void show_number(uint16_t number) {
    unsigned char fnd[4] = {0, 0, 0, 0};
    fnd[0] = ((number / 1000) % 10);
    fnd[1] = ((number / 100) % 10);
    fnd[2] = ((number / 10) % 10);
    fnd[3] = (number % 10);

    for (int i = 0; i < 4; i++) {
        PORTC = fnd_digit[fnd[i]];
        PORTG = fnd_select[i];
        _delay_us(2400);
    }
}

ISR(TIMER0_OVF_vect) {
    millis_count++;
    TCNT0 = 6;
}

ISR(TIMER2_OVF_vect) {
    if (alarm_on) {
        PORTB ^= (1 << PB4);  // PB4 토글 → 소리 발생
    }
    TCNT2 = 156;  // 약 1kHz 주파수 (조절 가능)
}

void timer_init() {
    TCCR0 |= (1 << CS02);
    TIMSK |= (1 << TOIE0);
    TCNT0 = 6;

    TCCR2 = (1 << CS22);      // Prescaler 64
    TIMSK |= (1 << TOIE2);    // Timer2 오버플로우 인터럽트 활성화
    TCNT2 = 156;

    // 부저 핀 출력 설정
    DDRB |= (1 << PB4);
    PORTB &= ~(1 << PB4);     // 초기값 LOW

    sei();
}

unsigned long millis() {
    unsigned long m;
    cli();
    m = millis_count;
    sei();
    return m;
}

void alarm_start_beep() {
    alarm_on = 1;
    alarm_start = millis();
}

void alarm_stop() {
    alarm_on = 0;
    PORTB &= ~(1 << PB4);  // 부저 OFF
}

void alarm_check() {
    // 알람 지속시간이 지나면 자동 정지
    if (alarm_on && (millis() - alarm_start > ALARM_DURATION)) {
        alarm_stop();
    }
}


void uart_init() {
    UBRR0H = 0;
    UBRR0L = 8;

    UCSR0B = 0x18;
    UCSR0C = 0x06;
}

uint8_t uart_available() {
    return (UCSR0A & 0x80) ? 1 : 0;
}

void putchar0(unsigned char c) {
    while (!(UCSR0A & 0x20));
    UDR0 = c;
}

unsigned char getchar0() {
    while (!(UCSR0A & 0x80));
    return UDR0;
}

void puts0(const char *ptr) {
    while (*ptr != NULL) putchar0(*ptr++);
}

void print_number(unsigned short num) {
    unsigned char buf[6];
    int i = 0;

    if (num == 0) {
        putchar0('0');
        return;
    }

    while (num > 0) {
        buf[i++] = (num % 10) + '0';
        num /= 10;
    }

    // 역순으로 출력
    while (i > 0) {
        putchar0(buf[--i]);
    }
}


void adc_int() {
    ADMUX = (1 << REFS0) | 0x01;
    ADCSRA = (1<<ADEN) | (1<<ADPS2) |(1 << ADPS1) | (1 <<ADPS0);
}

unsigned short read_adc() {
    unsigned char adc_low, adc_high;
    unsigned short value;

    ADCSRA |= (1<<ADSC);

    while ((ADCSRA & (1<<ADIF)) != (1<<ADIF));

    adc_low = ADCL;
    adc_high = ADCH;
    value = (adc_high << 8) | adc_low;
    // print_number(value);
    // puts0("\r\n");
    return value;
}

// 이동평균 필터 (노이즈 제거)
uint16_t smoothFilter(uint16_t newVal) {
    // 가중 이동평균: 75% 기존 + 25% 새값
    smoothed = (smoothed * 3 + newVal) / 4;
    return smoothed;
}

// BPM 계산 (중간값 평균)
uint16_t calculateBPM() {
    // 10개 샘플이 모이지 않으면 0
    if (sampleTime[9] == 0) {
        return 0;
    }

    // 버블 정렬
    uint32_t Arrange[10];
    for (int i = 0; i < 10; i++) {
        Arrange[i] = sampleTime[i];
    }

    uint32_t temp;
    for (int i = 9; i > 0; i--) {
        for (int j = 0; j < i; j++) {
            if (Arrange[j] > Arrange[j + 1]) {
                temp = Arrange[j];
                Arrange[j] = Arrange[j + 1];
                Arrange[j + 1] = temp;
            }
        }
    }

    // 편차가 너무 크면 불안정
    if ((Arrange[7] - Arrange[3]) > 200) {
        return 0;
    }

    // 중간 5개 평균
    temp = 0;
    for (int i = 3; i <= 7; i++) {
        temp += Arrange[i];
    }

    return (uint16_t)(300000UL / temp);
}

// 피크 검출 및 심박수 반환
uint16_t heartrate_getRate() {
    uint16_t raw = read_adc();
    uint16_t current = smoothFilter(raw);

    uint16_t bpm = 0;

    // 상승 구간 감지: 현재 > 이전
    if (current > prev_smoothed) {
        risingFlag = 1;
    }

    // 피크 감지: 상승 후 하강 시작 (이전값이 현재와 2단계전보다 큼)
    if (risingFlag && prev_smoothed >= current && prev_smoothed > prev_smoothed2) {
        unsigned long now = millis();
        uint32_t interval = now - lastTim;
        lastTim = now;
        risingFlag = 0;

        // 유효 범위: 300~2000ms (30~200 BPM)
        if (interval > 300 && interval < 2000) {
            sampleTime[timeFlag++] = interval;
            if (timeFlag > 9) timeFlag = 0;

            bpm = calculateBPM();
        }
    }

    // 값 시프트
    prev_smoothed2 = prev_smoothed;
    prev_smoothed = current;

    return bpm;
}

int main(void) {
    fnd_init();
    timer_init();
    uart_init();
    adc_int();


    uint16_t displayBPM = 0;
    unsigned long lastSample = 0;
    while (1) {
        unsigned long now = millis();

        if (uart_available()) {
            unsigned char received = getchar0();
            if (received == 'E') {
                alarm_start_beep();
            }
        }

        alarm_check();

        if (now - lastSample > 10) {
            uint16_t bpm = heartrate_getRate();
            if (bpm > 0) {
                displayBPM = bpm;
                print_number(bpm);
                puts0("\r\n");
            }
            lastSample = now;
        }
        show_number(displayBPM);
    }

    return 0;
}