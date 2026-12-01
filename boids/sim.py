"""Boids simulation core - pure Python, no GUI."""
import math
import random


class Boid:
    """A boid with position and velocity on a 2D plane."""

    def __init__(self, x=None, y=None):
        if x is None:
            self.pos = (random.random() * WORLD_WIDTH, random.random() * WORLD_HEIGHT)
        else:
            self.pos = (x, y)
        # Random initial velocity with magnitude between 0 and MAX_SPEED
        angle = random.random() * 2 * math.pi
        mag = random.random() * MAX_SPEED
        self.vel = (math.cos(angle) * mag, math.sin(angle) * mag)

    def reset_position(self):
        """Reset boid to a random position within bounds."""
        self.pos = (random.random() * WORLD_WIDTH, random.random() * WORLD_HEIGHT)

    def add(self, dx, dy):
        """Add velocity vector components."""
        self.vel = (self.vel[0] + dx, self.vel[1] + dy)

    def apply_force(self, force_x, force_y, mass=1.0):
        """Apply a force to the boid and limit max speed."""
        # F = ma, so we add force/mass to velocity for simplicity (mass=1)
        self.add(force_x, force_y)

        # Limit to MAX_SPEED
        vx, vy = self.vel
        mag = math.sqrt(vx * vx + vy * vy)
        if mag > MAX_SPEED:
            scale = MAX_SPEED / mag
            self.vel = (vx * scale, vy * scale)

    def update(self, dt=1.0):
        """Update position by velocity * dt."""
        dx = self.vel[0] * dt
        dy = self.vel[1] * dt
        self.pos = (self.pos[0] + dx, self.pos[1] + dy)

    def wrap_position(self):
        """Wrap position to stay within bounds (toroidal world)."""
        if self.pos[0] < 0:
            self.pos = (self.pos[0] + WORLD_WIDTH, self.pos[1])
        elif self.pos[0] >= WORLD_WIDTH:
            self.pos = (self.pos[0] - WORLD_WIDTH, self.pos[1])
        if self.pos[1] < 0:
            self.pos = (self.pos[0], self.pos[1] + WORLD_HEIGHT)
        elif self.pos[1] >= WORLD_HEIGHT:
            self.pos = (self.pos[0], self.pos[1] - WORLD_HEIGHT)

    def distance_to(self, other):
        """Return Euclidean distance to another boid."""
        dx = self.pos[0] - other.pos[0]
        dy = self.pos[1] - other.pos[1]
        return math.sqrt(dx * dx + dy * dy)


class Flock:
    """A flock of boids with the three basic behaviors."""

    def __init__(self, n_boids=60, obstacles=None):
        self.boids = [Boid() for _ in range(n_boids)]
        self.obstacles = list(obstacles) if obstacles else []
        
        # Separation: weight and enabled flag
        self.separation_weight = SEPARATION_WEIGHT
        self.separation_enabled = True
        # Alignment: weight and enabled flag
        self.alignment_weight = ALIGNMENT_WEIGHT
        self.alignment_enabled = True
        # Cohesion: weight and enabled flag
        self.cohesion_weight = COHESION_WEIGHT
        self.cohesion_enabled = True

    def update(self):
        """Update all boids' positions."""
        for boid in self.boids:
            # Apply flocking forces
            if self.separation_enabled:
                self.apply_separation(boid)
            if self.alignment_enabled:
                self.apply_alignment(boid)
            if self.cohesion_enabled:
                self.apply_cohesion(boid)

            # Avoid obstacles
            for obs in self.obstacles:
                self.apply_obstacle_avoidance(boid, obs)

            # Limit speed and update position
            boid.apply_force(0, 0)
            boid.update()
            
            # Wrap position if it escaped bounds (safety for strong forces)
            boid.wrap_position()

    def apply_separation(self, boid):
        """Separation: steer to avoid crowding local boids."""
        steering = (0.0, 0.0)
        threshold = SEPARATION_THRESHOLD

        for other in self.boids:
            d = boid.distance_to(other)
            if 0 < d < threshold:
                angle = math.atan2(other.pos[1] - boid.pos[1],
                                  other.pos[0] - boid.pos[0])
                force_x = math.cos(angle) * (threshold - d)
                force_y = math.sin(angle) * (threshold - d)
                steering = (steering[0] + force_x, steering[1] + force_y)

        if boid.vel[0] ** 2 + boid.vel[1] ** 2 != 0:
            # Normalize to MAX_SPEED
            mag = math.sqrt(steering[0] ** 2 + steering[1] ** 2)
            if mag > 0:
                scale = SEPARATION_WEIGHT / mag
                steering = (steering[0] * scale, steering[1] * scale)

        boid.apply_force(steering[0], steering[1])

    def apply_alignment(self, boid):
        """Alignment: steer towards the average heading of nearby boids."""
        neighbors = []
        for other in self.boids:
            d = boid.distance_to(other)
            if 0 < d < ALIGNMENT_THRESHOLD:
                neighbors.append(other)

        if len(neighbors) == 0:
            return

        # Average velocity
        avg_x = sum(b.vel[0] for b in neighbors) / len(neighbors)
        avg_y = sum(b.vel[1] for b in neighbors) / len(neighbors)

        angle = math.atan2(avg_y, avg_x)
        force_x = math.cos(angle) * MAX_SPEED * self.alignment_weight
        force_y = math.sin(angle) * MAX_SPEED * self.alignment_weight
        boid.apply_force(force_x, force_y)

    def apply_cohesion(self, boid):
        """Cohesion: steer to move toward average position of nearby boids."""
        neighbors = []
        for other in self.boids:
            d = boid.distance_to(other)
            if 0 < d < COHESION_THRESHOLD:
                neighbors.append(other)

        if len(neighbors) == 0:
            return

        # Average position
        avg_x = sum(b.pos[0] for b in neighbors) / len(neighbors)
        avg_y = sum(b.pos[1] for b in neighbors) / len(neighbors)

        angle = math.atan2(avg_y - boid.pos[1], avg_x - boid.pos[0])
        force_x = math.cos(angle) * MAX_SPEED * self.cohesion_weight
        force_y = math.sin(angle) * MAX_SPEED * self.cohesion_weight
        boid.apply_force(force_x, force_y)

    def apply_obstacle_avoidance(self, boid, obstacle):
        """Avoid circular obstacle. Steer away if inside or near."""
        dx = boid.pos[0] - obstacle['x']
        dy = boid.pos[1] - obstacle['y']
        dist_sq = dx * dx + dy * dy
        
        # If within obstacle radius or close to it, push away
        if dist_sq < obstacle['radius'] ** 2:
            if math.sqrt(dist_sq) > 0.001:
                push_dist = obstacle['radius'] - math.sqrt(dist_sq)
                force_x = dx * push_dist
                force_y = dy * push_dist
                boid.apply_force(force_x, force_y)

    def clamp_position(self):
        """Reset position if it escaped bounds (safety for strong forces)."""
        if self.pos[0] < 0 or self.pos[0] >= WORLD_WIDTH:
            self.pos = (WORLD_WIDTH * 0.5, self.pos[1])
        if self.pos[1] < 0 or self.pos[1] >= WORLD_HEIGHT:
            self.pos = (self.pos[0], WORLD_HEIGHT * 0.5)


# Obstacle settings for check.py and app.py
OBSTACLE_RADIUS = 40


WORLD_WIDTH = 600
WORLD_HEIGHT = 400
MAX_SPEED = 2.5
SEPARATION_THRESHOLD = 30
SEPARATION_WEIGHT = 1.5
ALIGNMENT_THRESHOLD = 70
ALIGNMENT_WEIGHT = 1.0
COHESION_THRESHOLD = 80
COHESION_WEIGHT = 1.0
