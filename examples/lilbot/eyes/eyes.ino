// Dedicated Lil-Bot face. This standalone sketch does not load the walk
// controller, IMU, radios, servo libraries, or any entity credentials.
#include <Arduino.h>
#include <U8g2lib.h>
#include <esp_random.h>
#include "eye_link.h"

U8G2_SH1106_128X64_NONAME_F_HW_I2C oled(U8G2_R0, U8X8_PIN_NONE, 7, 10);
EyeLink linkState(0);

void setup() {
  Serial.begin(115200);
  linkState.counter = esp_random();
  oled.begin();
}

void loop() {
  static uint32_t rendered = 0;
  static uint8_t previous = 255;
  uint32_t now = millis();
  if (linkState.advertise(now) && Serial) {
    Serial.printf("EYE1 READY %s\n", linkState.nonce);
  }
  // Bound input work even if the port is noisy.
  for (int budget = 48; budget && Serial.available(); --budget) {
    if (linkState.input((char)Serial.read(), millis())) {
      Serial.printf("EYE1 ACK %s %u\n", linkState.nonce, (unsigned)linkState.pose);
    }
  }
  now = millis();
  linkState.tick(now);
  if (previous != linkState.pose || (linkState.pose && now - rendered >= 50)) {
    previous = linkState.pose;
    rendered = now;
    oled.clearBuffer();
    for (int y = 0; y < 64; ++y)
      for (int x = 0; x < 128; ++x)
        if (eyePixel(previous, now - linkState.changed, x, y)) oled.drawPixel(x, y);
    oled.sendBuffer();
  }
  delay(2);
}
