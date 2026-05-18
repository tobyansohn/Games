import pygame
import math
import sys

pygame.init()

# ── Constants ────────────────────────────────────────────────────────────────
W, H = 520, 820
FPS = 60

# Colors
C_BG         = (30,  30,  40)
C_LANE       = (220, 200, 160)
C_GUTTER     = (160, 140, 100)
C_ARROWS     = (180, 140,  80)
C_BALL       = ( 30,  80, 180)
C_BALL_SHINE = (100, 150, 220)
C_PIN_UP     = (240, 240, 240)
C_PIN_DOWN   = (130, 110,  90)
C_PIN_RING   = (180, 180, 180)
C_POWER_BG   = ( 60,  60,  70)
C_POWER_FG   = (220,  80,  50)
C_POWER_OK   = ( 80, 200,  80)
C_TEXT       = (240, 240, 240)
C_STRIKE     = (255, 200,  30)
C_SPARE      = (100, 200, 255)
C_SCORE_BG   = ( 20,  20,  30)
C_AIM        = (255, 255, 100)

LANE_X      = 80
LANE_W      = 360
LANE_TOP    = 60
LANE_BOTTOM = H - 60

PIN_RADIUS  = 14
BALL_RADIUS = 20
BALL_START  = (W // 2, LANE_BOTTOM - 30)

# Pin layout: standard triangle, pin 1 = head pin (closest to bowler)
# Rows from front (closest to bowler) to back
PIN_SPACING = 38
PIN_BASE_Y  = LANE_TOP + 160

def pin_positions():
    cx = W // 2
    rows = [
        [0],          # row 0 (front) – pin 1
        [1, 2],       # row 1         – pins 2,3
        [3, 4, 5],    # row 2         – pins 4,5,6
        [6, 7, 8, 9], # row 3 (back)  – pins 7,8,9,10
    ]
    positions = [None] * 10
    for row_i, row in enumerate(rows):
        y = PIN_BASE_Y + row_i * PIN_SPACING
        total_w = (len(row) - 1) * PIN_SPACING
        for col_i, pin_idx in enumerate(row):
            x = cx - total_w // 2 + col_i * PIN_SPACING
            positions[pin_idx] = [float(x), float(y)]
    return positions


# ── Scoring ──────────────────────────────────────────────────────────────────
def calculate_score(frames):
    """frames = list of rolls per frame. Returns (total, frame_totals list)."""
    rolls = []
    for f in frames:
        rolls.extend(f)

    score = 0
    ri = 0
    frame_scores = []
    for f in range(10):
        if ri >= len(rolls):
            frame_scores.append(None)
            continue
        if f == 9:
            s = sum(rolls[ri:ri + 3]) if len(rolls) >= ri + 3 else None
        elif rolls[ri] == 10:  # strike
            if len(rolls) >= ri + 3:
                s = 10 + rolls[ri+1] + rolls[ri+2]
            else:
                s = None
        elif rolls[ri] + rolls[ri+1] == 10:  # spare
            if len(rolls) >= ri + 3:
                s = 10 + rolls[ri+2]
            else:
                s = None
        else:
            s = rolls[ri] + rolls[ri+1]

        if s is None:
            frame_scores.append(None)
        else:
            score += s
            frame_scores.append(score)
        ri += 2 if rolls[ri] != 10 or f == 9 else 1

    return score, frame_scores


# ── Game state ────────────────────────────────────────────────────────────────
class Game:
    def __init__(self):
        self.screen = pygame.display.set_mode((W, H))
        pygame.display.set_caption("Bowling")
        self.clock = pygame.time.Clock()
        self.font_lg  = pygame.font.SysFont("Arial", 36, bold=True)
        self.font_md  = pygame.font.SysFont("Arial", 22, bold=True)
        self.font_sm  = pygame.font.SysFont("Arial", 15)
        self.reset_game()

    def reset_game(self):
        self.frames        = []      # list of lists of roll results
        self.current_frame = 0       # 0-indexed
        self.roll_in_frame = 0       # 0 or 1 (or 0-2 in 10th)
        self.pins          = pin_positions()
        self.pin_standing  = [True] * 10
        self.pin_vel       = [[0.0, 0.0]] * 10   # for knocked-pin slide
        self.ball_pos      = list(BALL_START)
        self.ball_vel      = [0.0, 0.0]
        self.ball_active   = False
        self.power         = 0.0
        self.charging      = False
        self.aim_angle     = 0.0     # radians from up; negative=left, positive=right
        self.state         = "aiming"   # aiming | charging | rolling | result | gameover
        self.result_msg    = ""
        self.result_timer  = 0
        self.knocked_this_roll = 0
        self.pins_before_roll  = [True] * 10
        # track which pins were up at start of frame (for spare calc)
        self.pins_at_frame_start = [True] * 10

    # ── helpers ──────────────────────────────────────────────────────────────

    def current_rolls_in_frame(self):
        if self.current_frame < len(self.frames):
            return self.frames[self.current_frame]
        return []

    def is_game_over(self):
        return self.current_frame >= 10

    def reset_pins_for_frame(self):
        self.pins          = pin_positions()
        self.pin_standing  = [True] * 10
        self.pin_vel       = [[0.0, 0.0]] * 10
        self.pins_at_frame_start = [True] * 10

    def reset_ball(self):
        self.ball_pos    = list(BALL_START)
        self.ball_vel    = [0.0, 0.0]
        self.ball_active = False
        self.power       = 0.0
        self.charging    = False
        self.state       = "aiming"

    # ── physics ──────────────────────────────────────────────────────────────

    def launch_ball(self):
        spd = 8 + self.power * 14          # px/frame at 60fps
        self.ball_vel = [
            math.sin(self.aim_angle) * spd,
            -math.cos(self.aim_angle) * spd,
        ]
        self.ball_active   = True
        self.state         = "rolling"
        self.knocked_this_roll = 0
        self.pins_before_roll  = list(self.pin_standing)

    def update_physics(self):
        if not self.ball_active:
            return

        # Move ball
        self.ball_pos[0] += self.ball_vel[0]
        self.ball_pos[1] += self.ball_vel[1]

        # Slight friction
        self.ball_vel[0] *= 0.995
        self.ball_vel[1] *= 0.995

        # Ball–pin collisions
        for i in range(10):
            if not self.pin_standing[i]:
                continue
            px, py = self.pins[i]
            dx = self.ball_pos[0] - px
            dy = self.ball_pos[1] - py
            dist = math.hypot(dx, dy)
            if dist < BALL_RADIUS + PIN_RADIUS:
                # Knock pin
                self.pin_standing[i] = False
                self.knocked_this_roll += 1
                # Transfer some ball momentum to pin
                if dist > 0:
                    nx, ny = dx / dist, dy / dist
                    speed = math.hypot(*self.ball_vel)
                    self.pin_vel[i] = [-nx * speed * 0.5, -ny * speed * 0.5]
                # Slightly deflect ball
                if dist > 0:
                    nx, ny = dx / dist, dy / dist
                    dot = self.ball_vel[0]*nx + self.ball_vel[1]*ny
                    self.ball_vel[0] -= 0.4 * dot * nx
                    self.ball_vel[1] -= 0.4 * dot * ny

        # Move falling pins (chain reaction simplified)
        new_pin_vel = [list(v) for v in self.pin_vel]
        for i in range(10):
            if self.pin_standing[i]:
                continue
            self.pins[i][0] += self.pin_vel[i][0]
            self.pins[i][1] += self.pin_vel[i][1]
            new_pin_vel[i][0] *= 0.85
            new_pin_vel[i][1] *= 0.85
            # Fallen pin can knock standing pins
            for j in range(10):
                if i == j or not self.pin_standing[j]:
                    continue
                dx = self.pins[i][0] - self.pins[j][0]
                dy = self.pins[i][1] - self.pins[j][1]
                dist = math.hypot(dx, dy)
                if dist < PIN_RADIUS * 2.2:
                    self.pin_standing[j] = False
                    self.knocked_this_roll += 1
                    spd = math.hypot(*self.pin_vel[i])
                    if dist > 0:
                        new_pin_vel[j] = [
                            -(dx/dist) * spd * 0.7,
                            -(dy/dist) * spd * 0.7,
                        ]
        self.pin_vel = new_pin_vel

        # Ball out of bounds?
        bx, by = self.ball_pos
        if by < LANE_TOP - 60 or bx < LANE_X - 40 or bx > LANE_X + LANE_W + 40:
            self.finish_roll()

    def finish_roll(self):
        knocked = sum(1 for i in range(10)
                      if self.pins_before_roll[i] and not self.pin_standing[i])
        self.ball_active = False

        if self.current_frame < len(self.frames):
            frame = self.frames[self.current_frame]
        else:
            frame = []
            self.frames.append(frame)

        frame.append(knocked)

        # Decide next action
        if self.current_frame < 9:
            if self.roll_in_frame == 0:
                if knocked == 10:  # strike
                    self.result_msg = "STRIKE!"
                    self.result_timer = 90
                    self.state = "result"
                    self.advance_frame()
                else:
                    self.roll_in_frame = 1
                    self.reset_ball()
                    self.state = "aiming"
            else:
                total = frame[0] + frame[1]
                if total == 10:
                    self.result_msg = "SPARE!"
                    self.result_timer = 75
                    self.state = "result"
                else:
                    self.state = "result"
                    self.result_msg = f"{knocked} pin{'s' if knocked != 1 else ''}"
                    self.result_timer = 60
                self.advance_frame()
        else:
            # 10th frame: up to 3 rolls
            if self.roll_in_frame == 0:
                if knocked == 10:
                    self.result_msg = "STRIKE!"
                    self.result_timer = 90
                    self.state = "result"
                    self.roll_in_frame = 1
                    self.reset_pins_for_frame()
                    self.reset_ball()
                else:
                    self.roll_in_frame = 1
                    self.state = "aiming"
                    self.reset_ball()
            elif self.roll_in_frame == 1:
                first = frame[0]
                if first == 10:
                    # second roll after strike in 10th
                    if knocked == 10:
                        self.result_msg = "STRIKE!"
                        self.result_timer = 90
                        self.reset_pins_for_frame()
                    else:
                        self.result_msg = f"{knocked} pin{'s' if knocked != 1 else ''}"
                        self.result_timer = 60
                    self.state = "result"
                    self.roll_in_frame = 2
                    self.reset_ball()
                else:
                    if first + knocked == 10:
                        self.result_msg = "SPARE!"
                        self.result_timer = 75
                        self.reset_pins_for_frame()
                        self.roll_in_frame = 2
                        self.state = "result"
                        self.reset_ball()
                    else:
                        self.result_msg = f"{knocked} pin{'s' if knocked != 1 else ''}"
                        self.result_timer = 60
                        self.state = "result"
                        self.current_frame = 10  # done
            elif self.roll_in_frame == 2:
                first, second = frame[0], frame[1]
                if first == 10 and second == 10 and knocked == 10:
                    self.result_msg = "TURKEY! Perfect!"
                    self.result_timer = 120
                else:
                    self.result_msg = f"{knocked} pin{'s' if knocked != 1 else ''}"
                    self.result_timer = 60
                self.state = "result"
                self.current_frame = 10  # done

    def advance_frame(self):
        self.current_frame += 1
        self.roll_in_frame  = 0
        if self.current_frame < 10:
            self.reset_pins_for_frame()
        self.reset_ball()

    # ── drawing ──────────────────────────────────────────────────────────────

    def draw_lane(self):
        # Gutters
        pygame.draw.rect(self.screen, C_GUTTER,
                         (LANE_X - 30, LANE_TOP, 30, LANE_BOTTOM - LANE_TOP))
        pygame.draw.rect(self.screen, C_GUTTER,
                         (LANE_X + LANE_W, LANE_TOP, 30, LANE_BOTTOM - LANE_TOP))
        # Lane surface
        pygame.draw.rect(self.screen, C_LANE,
                         (LANE_X, LANE_TOP, LANE_W, LANE_BOTTOM - LANE_TOP))
        # Lane border
        pygame.draw.rect(self.screen, C_GUTTER,
                         (LANE_X, LANE_TOP, LANE_W, LANE_BOTTOM - LANE_TOP), 3)

        # Approach dots
        for dx in [-80, -40, 0, 40, 80]:
            cx = W // 2 + dx
            pygame.draw.circle(self.screen, C_ARROWS, (cx, LANE_BOTTOM - 80), 4)

        # Arrow markers
        for dx in [-80, -40, 0, 40, 80]:
            cx = W // 2 + dx
            pts = [(cx, LANE_BOTTOM - 200),
                   (cx - 8, LANE_BOTTOM - 215),
                   (cx + 8, LANE_BOTTOM - 215)]
            pygame.draw.polygon(self.screen, C_ARROWS, pts)

    def draw_pins(self):
        for i, (px, py) in enumerate(self.pins):
            color = C_PIN_UP if self.pin_standing[i] else C_PIN_DOWN
            pygame.draw.circle(self.screen, color, (int(px), int(py)), PIN_RADIUS)
            pygame.draw.circle(self.screen, C_PIN_RING, (int(px), int(py)), PIN_RADIUS, 2)

    def draw_ball(self):
        bx, by = int(self.ball_pos[0]), int(self.ball_pos[1])
        pygame.draw.circle(self.screen, C_BALL, (bx, by), BALL_RADIUS)
        pygame.draw.circle(self.screen, C_BALL_SHINE, (bx - 6, by - 6), 5)

    def draw_aim(self):
        if self.state not in ("aiming", "charging"):
            return
        bx, by = self.ball_pos
        length = 180
        ex = bx + math.sin(self.aim_angle) * length
        ey = by - math.cos(self.aim_angle) * length
        # Dashed line
        steps = 12
        for k in range(steps):
            if k % 2 == 0:
                x1 = bx + math.sin(self.aim_angle) * length * k / steps
                y1 = by - math.cos(self.aim_angle) * length * k / steps
                x2 = bx + math.sin(self.aim_angle) * length * (k+1) / steps
                y2 = by - math.cos(self.aim_angle) * length * (k+1) / steps
                pygame.draw.line(self.screen, C_AIM,
                                 (int(x1), int(y1)), (int(x2), int(y2)), 2)
        # Arrowhead
        pygame.draw.circle(self.screen, C_AIM, (int(ex), int(ey)), 5)

    def draw_power_meter(self):
        if self.state not in ("aiming", "charging"):
            return
        mx, my = 30, 200
        mw, mh = 18, 300
        pygame.draw.rect(self.screen, C_POWER_BG, (mx, my, mw, mh), border_radius=6)
        fill_h = int(mh * self.power)
        color  = C_POWER_FG if self.power < 0.85 else C_POWER_OK
        if fill_h > 0:
            pygame.draw.rect(self.screen, color,
                             (mx, my + mh - fill_h, mw, fill_h), border_radius=4)
        pygame.draw.rect(self.screen, C_TEXT, (mx, my, mw, mh), 2, border_radius=6)
        lbl = self.font_sm.render("PWR", True, C_TEXT)
        self.screen.blit(lbl, (mx - 2, my + mh + 6))

    def draw_scoreboard(self):
        sb_x, sb_y = 0, H - 140
        pygame.draw.rect(self.screen, C_SCORE_BG, (0, sb_y, W, 140))
        pygame.draw.line(self.screen, C_GUTTER, (0, sb_y), (W, sb_y), 2)

        cell_w = W // 10
        _, frame_scores = calculate_score(self.frames)

        for f in range(10):
            cx = f * cell_w
            # Frame box
            pygame.draw.rect(self.screen, C_SCORE_BG, (cx, sb_y, cell_w, 140))
            pygame.draw.rect(self.screen, C_GUTTER, (cx, sb_y, cell_w, 140), 1)

            # Frame number
            fn = self.font_sm.render(str(f + 1), True, (100, 100, 120))
            self.screen.blit(fn, (cx + 4, sb_y + 4))

            rolls = self.frames[f] if f < len(self.frames) else []

            if f < 9:
                # Roll 1
                if len(rolls) >= 1:
                    r1 = "X" if rolls[0] == 10 else str(rolls[0])
                    col = C_STRIKE if rolls[0] == 10 else C_TEXT
                    t = self.font_sm.render(r1, True, col)
                    self.screen.blit(t, (cx + cell_w - 30, sb_y + 22))
                # Roll 2
                if len(rolls) >= 2:
                    if rolls[0] == 10:
                        r2 = "-"
                    elif rolls[0] + rolls[1] == 10:
                        r2 = "/"
                    else:
                        r2 = str(rolls[1])
                    col = C_SPARE if (rolls[0] != 10 and rolls[0]+rolls[1]==10) else C_TEXT
                    t = self.font_sm.render(r2, True, col)
                    self.screen.blit(t, (cx + cell_w - 14, sb_y + 22))
            else:
                # 10th frame: 3 rolls possible
                syms = []
                for ri, r in enumerate(rolls):
                    if ri == 0:
                        syms.append(("X" if r == 10 else str(r),
                                     C_STRIKE if r == 10 else C_TEXT))
                    elif ri == 1:
                        prev = rolls[0]
                        if prev == 10:
                            syms.append(("X" if r == 10 else str(r),
                                         C_STRIKE if r == 10 else C_TEXT))
                        elif prev + r == 10:
                            syms.append(("/", C_SPARE))
                        else:
                            syms.append((str(r), C_TEXT))
                    elif ri == 2:
                        syms.append(("X" if r == 10 else str(r),
                                     C_STRIKE if r == 10 else C_TEXT))
                offsets = [cx + 6, cx + cell_w//2 - 4, cx + cell_w - 14]
                for si, (sym, col) in enumerate(syms):
                    t = self.font_sm.render(sym, True, col)
                    self.screen.blit(t, (offsets[si], sb_y + 22))

            # Cumulative score
            if f < len(frame_scores) and frame_scores[f] is not None:
                sc = self.font_md.render(str(frame_scores[f]), True, C_TEXT)
                self.screen.blit(sc, (cx + cell_w//2 - sc.get_width()//2, sb_y + 100))

    def draw_hud(self):
        frame_num  = min(self.current_frame + 1, 10)
        roll_label = f"Frame {frame_num}  •  Roll {self.roll_in_frame + 1}"
        if self.is_game_over():
            _, fs = calculate_score(self.frames)
            total = fs[-1] if fs and fs[-1] is not None else sum(
                r for f in self.frames for r in f)
            roll_label = f"Game over!  Final score: {total}"
        t = self.font_md.render(roll_label, True, C_TEXT)
        self.screen.blit(t, (W//2 - t.get_width()//2, 20))

    def draw_result(self):
        if self.state == "result" and self.result_timer > 0:
            alpha = min(255, self.result_timer * 6)
            col   = C_STRIKE if "STRIKE" in self.result_msg else (
                    C_SPARE  if "SPARE"  in self.result_msg else C_TEXT)
            t = self.font_lg.render(self.result_msg, True, col)
            self.screen.blit(t, (W//2 - t.get_width()//2, H//2 - 40))

    def draw_instructions(self):
        if self.state in ("aiming", "charging") and not self.is_game_over():
            lines = [
                "← → or Mouse  Aim",
                "Hold SPACE     Charge power",
                "Release SPACE  Throw",
            ]
            for i, line in enumerate(lines):
                t = self.font_sm.render(line, True, (150, 150, 170))
                self.screen.blit(t, (LANE_X + LANE_W + 16, 200 + i * 22))

        if self.is_game_over():
            t = self.font_md.render("Press R to play again", True, C_TEXT)
            self.screen.blit(t, (W//2 - t.get_width()//2, H//2 + 10))

    # ── main loop ─────────────────────────────────────────────────────────────

    def run(self):
        while True:
            dt = self.clock.tick(FPS)

            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    pygame.quit(); sys.exit()

                if event.type == pygame.KEYDOWN:
                    if event.key == pygame.K_r:
                        self.reset_game()

                    if not self.is_game_over():
                        if event.key == pygame.K_SPACE and self.state == "aiming":
                            self.state    = "charging"
                            self.charging = True
                            self.power    = 0.0

                    if event.key == pygame.K_ESCAPE:
                        pygame.quit(); sys.exit()

                if event.type == pygame.KEYUP:
                    if event.key == pygame.K_SPACE and self.state == "charging":
                        self.launch_ball()

            # Aim with mouse or arrow keys
            if self.state in ("aiming", "charging") and not self.is_game_over():
                keys = pygame.key.get_pressed()
                if keys[pygame.K_LEFT]:
                    self.aim_angle -= 0.02
                if keys[pygame.K_RIGHT]:
                    self.aim_angle += 0.02
                self.aim_angle = max(-0.6, min(0.6, self.aim_angle))

                # Mouse aim
                mx, _ = pygame.mouse.get_pos()
                bx     = self.ball_pos[0]
                offset = (mx - bx) / (LANE_W / 2)
                self.aim_angle = max(-0.6, min(0.6, offset * 0.6))

                # Charge power
                if self.state == "charging":
                    self.power = min(1.0, self.power + 0.018)

            # Result timer → auto-advance
            if self.state == "result":
                self.result_timer -= 1
                if self.result_timer <= 0:
                    if self.is_game_over():
                        self.state = "gameover"
                    else:
                        self.state = "aiming"

            self.update_physics()

            # Draw
            self.screen.fill(C_BG)
            self.draw_lane()
            self.draw_pins()
            if not self.is_game_over() or self.ball_active:
                self.draw_ball()
            self.draw_aim()
            self.draw_power_meter()
            self.draw_hud()
            self.draw_result()
            self.draw_scoreboard()
            self.draw_instructions()

            pygame.display.flip()


if __name__ == "__main__":
    Game().run()
