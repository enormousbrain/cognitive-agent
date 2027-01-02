#pragma once

#include <stdint.h>
#include <stdio.h>
#include <string.h>

// Display-only wire contract. Keep this part independent of Arduino for
// native conformance tests. All durations are unsigned millis() differences.
struct EyeLink {
  static const uint32_t WINDOW = 400, HOLD = 2400;
  char line[20], nonce[9];
  uint32_t counter, offered = 0, changed = 0;
  uint8_t length = 0, pose = 0;
  bool fresh = true, available = false, overflow = false;

  explicit EyeLink(uint32_t seed) : counter(seed) {}

  bool advertise(uint32_t now) {
    if (!fresh && now - offered < WINDOW) return false;
    fresh = false;
    available = true;
    offered = now;
    snprintf(nonce, sizeof nonce, "%08lx", (unsigned long)++counter);
    return true;
  }

  bool input(char c, uint32_t now) {
    if (c != '\n') {
      if (length < sizeof line) line[length++] = c;
      else overflow = true;
      return false;
    }
    const bool ok = available && now - offered < WINDOW && !overflow &&
        length == sizeof line && !memcmp(line, "EYE1 SHOW ", 10) &&
        !memcmp(line + 10, nonce, 8) && line[18] == ' ' &&
        line[19] >= '0' && line[19] <= '5';
    length = 0;
    overflow = false;
    if (!ok) return false;
    available = false;
    pose = line[19] - '0';
    changed = now;
    return true;
  }

  void tick(uint32_t now) {
    if (now - changed >= HOLD) pose = 0;
  }
};

// Small, deterministic 128 x 64 monochrome sprite. The mirror in bot.mjs
// uses these same poses. No external coordinates, text or pin commands.
inline bool eyePixel(uint8_t pose, uint32_t age, int x, int y) {
  const bool left = x < 64;
  int dx = x - (left ? 37 : 91);
  int dy = y - 32;
  int w = 17, h = 16;
  if (!pose || (age >= 1120 && age < 1240)) h = 2;
  else if (pose == 2) {
    dx -= 4;
    dy += left ? 4 : 0;
    h = left ? 21 : 14;
  } else if (pose == 3) {
    dy -= 5;
    if (dy > dx * dx / 32 - 2) return false;
  } else if (pose == 4) {
    w = 20;
    h = 22;
    dy += (age / 220) % 2 ? 3 : 0;
  } else if (pose == 5) {
    dx += 4;
    h = 13;
    if (dy < (left ? dx : -dx) / 3 - 5) return false;
  }
  const int r = h < 10 ? h : 10;
  int u = (dx < 0 ? -dx : dx) - w + r;
  int v = (dy < 0 ? -dy : dy) - h + r;
  if (u < 0) u = 0;
  if (v < 0) v = 0;
  return u * u + v * v <= r * r;
}
