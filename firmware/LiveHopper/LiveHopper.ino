// MECH5950 Team 2 - Arduino Uno R3 / ATmega328P
// 115200 baud. HOPPER,1 on reset. All measurements carry a millis() stamp.
// I,t,CH2_mm,CH3_mm,CH4_mm,CH5_mm     timestamp at end of complete scan
// U,t,echo_us                            timestamp at trigger
// W,t,signed_counts                      timestamp when data ready
// x = invalid. No tare on reset. No output actuators.
#include <Wire.h>
#include "VL53L0X.h"

constexpr uint8_t DOUT_PIN = 2, SCK_PIN = 3, TRIG_PIN = 4, ECHO_PIN = 5;
constexpr uint8_t PCA = 0x70, FIRST_CH = 2, HEADS = 4;
constexpr uint16_t PING_MS = 65, HX_MISSING_MS = 270;
constexpr uint32_t IR_BUDGET_US = 40000UL;  // match SixCheck calibration
VL53L0X head[HEADS];
bool configured[HEADS], auxEnabled;
uint32_t retryAt[HEADS], lastPing, lastWeight;
uint8_t nextProbe;

static void beginRecord(char type, uint32_t t) {
  Serial.write(type);
  Serial.write(',');
  Serial.print(t);
}

static void readWeight(uint32_t now) {
  if (now - lastWeight < 70) return;  // 11.32 Hz. Limit polling a stuck-low line.
  if (digitalRead(DOUT_PIN)) {
    if (now - lastWeight >= HX_MISSING_MS) {
      lastWeight = now;
      beginRecord('W', now);
      Serial.println(F(",x"));
    }
    return;
  }
  lastWeight = now;
  uint32_t raw = 0;
  // Same 25-pulse A/128 transaction as HX711Burst. Keep SCK high pulses short.
  noInterrupts();
  for (uint8_t i = 0; i < 25; ++i) {
    digitalWrite(SCK_PIN, HIGH);
    delayMicroseconds(2);
    if (i < 24) raw = (raw << 1) | digitalRead(DOUT_PIN);
    digitalWrite(SCK_PIN, LOW);
    delayMicroseconds(2);
  }
  const bool returnedHigh = digitalRead(DOUT_PIN);
  interrupts();
  beginRecord('W', now);
  Serial.write(',');
  if (!returnedHigh || raw == 0x800000UL || raw == 0x7FFFFFUL) {
    Serial.println('x');
    return;
  }
  if (raw & 0x800000UL) raw |= 0xFF000000UL;
  Serial.println((int32_t)raw);
}

static void ping(uint32_t now) {
  if (now - lastPing < PING_MS) return;
  lastPing = now;
  unsigned long echo = 0;
  if (digitalRead(ECHO_PIN) == LOW) {
    digitalWrite(TRIG_PIN, HIGH);
    delayMicroseconds(12);
    digitalWrite(TRIG_PIN, LOW);
    echo = pulseIn(ECHO_PIN, HIGH, 26000UL);
  }
  beginRecord('U', now);
  Serial.write(',');
  if (echo >= 116UL && echo <= 23325UL) Serial.println(echo);
  else Serial.println('x');
}

// Arduino AVR calls yield() during delay(), including the 28 ms sleep inside
// each single-shot read. No concurrent IR emitters, no delay() in this hook.
void yield() {
  if (!auxEnabled) return;
  readWeight(millis());
  ping(millis());
}

static bool linesHigh() {
  return digitalRead(A4) && digitalRead(A5);
}

static bool mux(uint8_t mask) {
  if (!linesHigh()) return false;
  Wire.clearWireTimeoutFlag();
  Wire.beginTransmission(PCA);
  Wire.write(mask);
  if (Wire.endTransmission() != 0 || Wire.getWireTimeoutFlag()) return false;
  delay(3);
  return linesHigh() && Wire.requestFrom(PCA, (uint8_t)1) == 1 &&
         !Wire.getWireTimeoutFlag() && Wire.read() == mask;
}

static bool selectHead(uint8_t i) {
  uint8_t mask = 1U << (FIRST_CH + i);
  if (mux(mask)) return true;
  // Never assume a channel switched correctly after a NACK.
  return mux(0) && mux(mask);
}

static void markMissing(uint8_t i) {
  configured[i] = false;
  retryAt[i] = millis() + 1600UL;
}

static bool initHead(uint8_t i) {
  VL53L0X &s = head[i];
  s.setTimeout(100);
  s.ioError = s.retries = 0;
  (void)s.timeoutOccurred();
  if (!mux(0)) return false;
  Wire.beginTransmission(0x29);
  if (Wire.endTransmission() != 2 || Wire.getWireTimeoutFlag()) return false;
  if (!selectHead(i)) return false;
  // A serial-open reset can interrupt the register-page sequence of a shot.
  s.writeReg(0xFF, 0);
  if (s.readReg(0xC0) != 0xEE || s.readReg(0xC1) != 0xAA ||
      s.readReg(0xC2) != 0x10 || s.ioError || Wire.getWireTimeoutFlag()) return false;
  if (!s.init() || s.ioError || Wire.getWireTimeoutFlag()) return false;
  return s.setMeasurementTimingBudget(IR_BUDGET_US) &&
         !s.ioError && !Wire.getWireTimeoutFlag();
}

static void probe(uint8_t i) {
  if (initHead(i)) configured[i] = true;
  else markMissing(i);
  mux(0);
}

static uint16_t rangeOne(uint8_t i) {
  if (!configured[i]) return 0;
  if (!selectHead(i)) {
    markMissing(i);
    return 0;
  }
  VL53L0X &s = head[i];
  s.ioError = s.retries = 0;
  s.rawStatus = 255;
  (void)s.timeoutOccurred();
  const uint16_t mm = s.readRangeSingleMillimeters();
  if (s.timeoutOccurred() || s.ioError || Wire.getWireTimeoutFlag()) {
    markMissing(i);
    return 0;
  }
  // A bad return is not a bus fault. Keep polling the sensor next scan.
  return s.rawStatus == 11 && mm > 0 && mm < 8190 ? mm : 0;
}

void setup() {
  Serial.begin(115200);
  pinMode(DOUT_PIN, INPUT);
  digitalWrite(SCK_PIN, LOW);
  pinMode(SCK_PIN, OUTPUT);
  digitalWrite(TRIG_PIN, LOW);
  pinMode(TRIG_PIN, OUTPUT);
  pinMode(ECHO_PIN, INPUT);
  delay(320);
  Serial.println(F("HOPPER,1"));
  MCUCR |= _BV(PUD);  // external bus pullups, same as SixCheck
  Wire.begin();
  pinMode(A4, INPUT);
  pinMode(A5, INPUT);
  Wire.setClock(100000UL);
  Wire.setWireTimeout(10000UL, true);
  delay(4);
  for (uint8_t i = 0; i < HEADS; ++i) probe(i);
  lastWeight = millis() - 80;
  auxEnabled = true;
}

void loop() {
  // Keep a slow reinitialization out of the four-head timing window.
  for (uint8_t n = 0; n < HEADS; ++n) {
    uint8_t i = nextProbe;
    nextProbe = (nextProbe + 1) % HEADS;
    if (!configured[i] && (int32_t)(millis() - retryAt[i]) >= 0) {
      probe(i);
      break;
    }
  }
  uint32_t started = millis();
  uint16_t mm[HEADS] = {};
  for (uint8_t i = 0; i < HEADS; ++i) {
    yield();
    mm[i] = rangeOne(i);
  }
  mux(0);
  // Keep providing fresh U/W when all optics are absent, without flooding I.
  while (millis() - started < 100UL) yield();
  beginRecord('I', millis());
  for (uint8_t i = 0; i < HEADS; ++i) {
    Serial.write(',');
    if (mm[i]) Serial.print(mm[i]);
    else Serial.write('x');
  }
  Serial.println();
}
