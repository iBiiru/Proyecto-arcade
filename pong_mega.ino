#include <MCUFRIEND_kbv.h>
#include <Adafruit_GFX.h>
#include <string.h>

MCUFRIEND_kbv tft;

const uint16_t COLOR_BACKGROUND = 0x0000;
const uint16_t COLOR_FOREGROUND = 0xFFFF;
const uint16_t COLOR_ACCENT = 0x07E0;
const uint16_t COLOR_SCORE = 0xFFE0;

const int PADDLE_WIDTH = 8;
const int PADDLE_HEIGHT = 56;
const int BALL_RADIUS = 5;
const int PADDLE_STEP = 22;
const unsigned long FRAME_INTERVAL_MS = 16;
const uint8_t SERIAL_BUFFER_SIZE = 24;

enum GameState {
  WAITING,
  PLAYING,
  GAME_OVER
};

GameState gameState = WAITING;

int screenWidth;
int screenHeight;
int courtTop;
int courtBottom;
int paddle1Y;
int paddle2Y;
int score1 = 0;
int score2 = 0;
float ballX;
float ballY;
float ballVelocityX;
float ballVelocityY;
unsigned long lastFrameAt = 0;

char serialBuffer[SERIAL_BUFFER_SIZE];
uint8_t serialBufferLength = 0;

int clampPaddleY(int y) {
  const int minimum = courtTop + 2;
  const int maximum = courtBottom - PADDLE_HEIGHT - 2;
  if (y < minimum) return minimum;
  if (y > maximum) return maximum;
  return y;
}

void drawScore() {
  tft.fillRect(0, 0, screenWidth, courtTop - 2, COLOR_BACKGROUND);
  tft.setTextColor(COLOR_SCORE, COLOR_BACKGROUND);
  tft.setTextSize(3);
  tft.setCursor(screenWidth / 2 - 48, 10);
  tft.print(score1);
  tft.setCursor(screenWidth / 2 + 28, 10);
  tft.print(score2);
}

void drawCourt() {
  tft.fillScreen(COLOR_BACKGROUND);
  tft.drawFastHLine(8, courtTop, screenWidth - 16, COLOR_FOREGROUND);
  tft.drawFastHLine(8, courtBottom, screenWidth - 16, COLOR_FOREGROUND);

  for (int y = courtTop + 8; y < courtBottom; y += 20) {
    tft.drawFastVLine(screenWidth / 2, y, 10, COLOR_FOREGROUND);
  }

  drawScore();
  tft.fillRect(18, paddle1Y, PADDLE_WIDTH, PADDLE_HEIGHT, COLOR_ACCENT);
  tft.fillRect(screenWidth - 18 - PADDLE_WIDTH, paddle2Y,
               PADDLE_WIDTH, PADDLE_HEIGHT, COLOR_ACCENT);
}

void drawWaitingScreen() {
  tft.fillScreen(COLOR_BACKGROUND);
  tft.setTextColor(COLOR_ACCENT, COLOR_BACKGROUND);
  tft.setTextSize(4);
  tft.setCursor(screenWidth / 2 - 72, screenHeight / 2 - 48);
  tft.print("PONG");

  tft.setTextColor(COLOR_FOREGROUND, COLOR_BACKGROUND);
  tft.setTextSize(2);
  tft.setCursor(screenWidth / 2 - 132, screenHeight / 2 + 4);
  tft.print("Esperando START...");
  tft.setTextSize(1);
  tft.setCursor(screenWidth / 2 - 93, screenHeight / 2 + 34);
  tft.print("W/S: jugador 1    Flechas: jugador 2");
}

void drawGameOver() {
  tft.fillRect(48, screenHeight / 2 - 25, screenWidth - 96, 54,
               COLOR_BACKGROUND);
  tft.setTextColor(COLOR_SCORE, COLOR_BACKGROUND);
  tft.setTextSize(2);
  tft.setCursor(screenWidth / 2 - 78, screenHeight / 2 - 16);
  tft.print(score1 == 5 ? "Gana jugador 1" : "Gana jugador 2");
  tft.setTextColor(COLOR_FOREGROUND, COLOR_BACKGROUND);
  tft.setTextSize(1);
  tft.setCursor(screenWidth / 2 - 57, screenHeight / 2 + 14);
  tft.print("Envia RESET para volver");
}

void resetToWaiting() {
  gameState = WAITING;
  score1 = 0;
  score2 = 0;
  paddle1Y = (courtTop + courtBottom - PADDLE_HEIGHT) / 2;
  paddle2Y = paddle1Y;
  drawWaitingScreen();
}

void startGame() {
  score1 = 0;
  score2 = 0;
  paddle1Y = (courtTop + courtBottom - PADDLE_HEIGHT) / 2;
  paddle2Y = paddle1Y;
  ballX = screenWidth / 2;
  ballY = (courtTop + courtBottom) / 2;
  ballVelocityX = 3.2;
  ballVelocityY = 2.1;
  gameState = PLAYING;
  drawCourt();
  tft.fillCircle((int)ballX, (int)ballY, BALL_RADIUS, COLOR_FOREGROUND);
}

void movePaddle(int &paddleY, int direction, int x) {
  tft.fillRect(x, paddleY, PADDLE_WIDTH, PADDLE_HEIGHT, COLOR_BACKGROUND);
  paddleY = clampPaddleY(paddleY + direction * PADDLE_STEP);
  tft.fillRect(x, paddleY, PADDLE_WIDTH, PADDLE_HEIGHT, COLOR_ACCENT);
}

void handleCommand(const char *command) {
  if (strcmp(command, "START") == 0) {
    if (gameState == WAITING) startGame();
    return;
  }

  if (strcmp(command, "RESET") == 0) {
    resetToWaiting();
    return;
  }

  if (gameState != PLAYING) return;

  if (strcmp(command, "P1U") == 0) {
    movePaddle(paddle1Y, -1, 18);
  } else if (strcmp(command, "P1D") == 0) {
    movePaddle(paddle1Y, 1, 18);
  } else if (strcmp(command, "P2U") == 0) {
    movePaddle(paddle2Y, -1, screenWidth - 18 - PADDLE_WIDTH);
  } else if (strcmp(command, "P2D") == 0) {
    movePaddle(paddle2Y, 1, screenWidth - 18 - PADDLE_WIDTH);
  }
}

void readSerialCommands() {
  while (Serial.available() > 0) {
    const char incoming = (char)Serial.read();
    if (incoming == '\r') continue;

    if (incoming == '\n') {
      serialBuffer[serialBufferLength] = '\0';
      if (serialBufferLength > 0) handleCommand(serialBuffer);
      serialBufferLength = 0;
    } else if (serialBufferLength < SERIAL_BUFFER_SIZE - 1) {
      serialBuffer[serialBufferLength++] = incoming;
    } else {
      serialBufferLength = 0;
    }
  }
}

void finishPoint(int player) {
  if (player == 1) {
    ++score1;
  } else {
    ++score2;
  }

  if (score1 >= 5 || score2 >= 5) {
    gameState = GAME_OVER;
    drawGameOver();
    return;
  }

  drawScore();
  ballX = screenWidth / 2;
  ballY = (courtTop + courtBottom) / 2;
  ballVelocityX = player == 1 ? 3.2 : -3.2;
  ballVelocityY = (score1 + score2) % 2 == 0 ? 2.1 : -2.1;
  tft.fillCircle((int)ballX, (int)ballY, BALL_RADIUS, COLOR_FOREGROUND);
}

void updateGame() {
  const unsigned long now = millis();
  if (now - lastFrameAt < FRAME_INTERVAL_MS) return;
  lastFrameAt = now;

  tft.fillCircle((int)ballX, (int)ballY, BALL_RADIUS, COLOR_BACKGROUND);
  ballX += ballVelocityX;
  ballY += ballVelocityY;

  if (ballY - BALL_RADIUS <= courtTop + 1 ||
      ballY + BALL_RADIUS >= courtBottom - 1) {
    ballVelocityY = -ballVelocityY;
    ballY += ballVelocityY;
  }

  if (ballVelocityX < 0 && ballX - BALL_RADIUS <= 18 + PADDLE_WIDTH &&
      ballY + BALL_RADIUS >= paddle1Y &&
      ballY - BALL_RADIUS <= paddle1Y + PADDLE_HEIGHT) {
    ballVelocityX = -ballVelocityX;
    ballX = 18 + PADDLE_WIDTH + BALL_RADIUS;
  } else if (ballVelocityX > 0 &&
             ballX + BALL_RADIUS >= screenWidth - 18 - PADDLE_WIDTH &&
             ballY + BALL_RADIUS >= paddle2Y &&
             ballY - BALL_RADIUS <= paddle2Y + PADDLE_HEIGHT) {
    ballVelocityX = -ballVelocityX;
    ballX = screenWidth - 18 - PADDLE_WIDTH - BALL_RADIUS;
  }

  if (ballX < 0) {
    finishPoint(2);
    return;
  }
  if (ballX > screenWidth) {
    finishPoint(1);
    return;
  }

  tft.fillCircle((int)ballX, (int)ballY, BALL_RADIUS, COLOR_FOREGROUND);
}

void setup() {
  Serial.begin(115200);

  uint16_t displayId = tft.readID();
  if (displayId == 0xD3D3 || displayId == 0x0000 || displayId == 0xFFFF) {
    displayId = 0x9486;
  }

  tft.begin(displayId);
  tft.setRotation(1);
  screenWidth = tft.width();
  screenHeight = tft.height();
  courtTop = 48;
  courtBottom = screenHeight - 12;
  paddle1Y = (courtTop + courtBottom - PADDLE_HEIGHT) / 2;
  paddle2Y = paddle1Y;

  Serial.print(F("TFT ID: 0x"));
  Serial.println(displayId, HEX);
  Serial.println(F("Pong listo. Envia START o RESET."));
  drawWaitingScreen();
}

void loop() {
  readSerialCommands();
  if (gameState == PLAYING) updateGame();
}
