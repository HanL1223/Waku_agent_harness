"""Headless checks for the boids simulation."""
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import random
from boids.sim import (Flock, Boid, WORLD_WIDTH, WORLD_HEIGHT, 
                        OBSTACLE_RADIUS, ALIGNMENT_THRESHOLD)


def run_checks(n_boids=60, steps=500, seed=42, obstacles=None):
    """Run headless simulation and check constraints.
    
    Returns:
        dict with keys: average_speed, avg_nn_distance, alignment_score
    """
    if obstacles is None:
        obstacles = [
            {'x': WORLD_WIDTH * 0.7, 'y': WORLD_HEIGHT * 0.3, 'radius': OBSTACLE_RADIUS},
        ]
    
    random.seed(seed)
    flock = Flock(n_boids=n_boids, obstacles=obstacles)
    
    # Track statistics over time (after initial transient)
    warmup = 50
    track_start = warmup
    
    speed_sum = 0.0
    nn_distance_sum = 0.0
    alignment_sum = 0.0
    count = 0
    
    for step in range(steps):
        # Update and wrap positions
        flock.update()
        
        # Skip warmup phase, only track steady state
        if step >= track_start:
            # Calculate average speed
            speeds = [b.vel[0]**2 + b.vel[1]**2 for b in flock.boids]
            speed_sum += sum(math.sqrt(s) for s in speeds)
            
            # Calculate average nearest-neighbour distance
            nn_distances = []
            for i, boid in enumerate(flock.boids):
                min_d = float('inf')
                for j, other in enumerate(flock.boids):
                    if i != j:
                        d = boid.distance_to(other)
                        if d < min_d:
                            min_d = d
                nn_distances.append(min_d)
            nn_distance_sum += sum(nn_distances) / len(nn_distances)
            
            # Calculate alignment score (0 to 1)
            alignment_scores = []
            for i, boid in enumerate(flock.boids):
                neighbors = [b for b in flock.boids if 0 < boid.distance_to(b) < ALIGNMENT_THRESHOLD]
                if len(neighbors) < 2:
                    # Can't measure alignment with insufficient neighbors
                    continue
                    
                # Compare boid's velocity direction to neighbors' average velocity
                avg_vx = sum(b.vel[0] for b in neighbors) / len(neighbors)
                avg_vy = sum(b.vel[1] for b in neighbors) / len(neighbors)
                
                boid_mag_sq = boid.vel[0]**2 + boid.vel[1]**2
                if boid_mag_sq < 0.001:
                    continue
                
                # Calculate angle between boid velocity and neighbor average velocity
                cos_angle = (boid.vel[0] * avg_vx + boid.vel[1] * avg_vy) / math.sqrt(boid_mag_sq)
                # Clamp to valid range
                cos_angle = max(-1.0, min(1.0, cos_angle))
                alignment_scores.append(cos_angle)
            
            if alignment_scores:
                alignment_sum += sum(alignment_scores) / len(alignment_scores)
        
        count += 1
    
    # Final checks for all boids in the last frame
    for boid in flock.boids:
        assert not (boid.pos[0] < 0 or boid.pos[0] >= WORLD_WIDTH), \
            f"Boid {id(boid)} x={boid.pos[0]:.2f} out of bounds [0, {WORLD_WIDTH})"
        assert not (boid.pos[1] < 0 or boid.pos[1] >= WORLD_HEIGHT), \
            f"Boid {id(boid)} y={boid.pos[1]:.2f} out of bounds [0, {WORLD_HEIGHT})"
    
    # Check no boids are inside obstacles
    for boid in flock.boids:
        for obs in obstacles:
            dx = boid.pos[0] - obs['x']
            dy = boid.pos[1] - obs['y']
            dist = math.sqrt(dx * dx + dy * dy)
            assert dist >= obs['radius'], \
                f"Boid inside obstacle! dist={dist:.2f} < radius={obs['radius']} " \
                f"at ({boid.pos[0]:.1f}, {boid.pos[1]:.1f})"
    
    for boid in flock.boids:
        assert not math.isnan(boid.vel[0]), "Boid velocity x is NaN"
        assert not math.isnan(boid.vel[1]), "Boid velocity y is NaN"
        assert not math.isinf(boid.vel[0]), "Boid velocity x is inf"
        assert not math.isinf(boid.vel[1]), "Boid velocity y is inf"
    
    avg_speed = speed_sum / (count - warmup)
    avg_nn_dist = nn_distance_sum / (count - warmup)
    avg_alignment = alignment_sum / (count - warmup)
    
    return {
        'average_speed': avg_speed,
        'avg_nn_distance': avg_nn_dist,
        'alignment_score': avg_alignment
    }


if __name__ == "__main__":
    print("Running boids headless checks with obstacle...")
    results = run_checks()
    print(f"  Average speed: {results['average_speed']:.3f}")
    print(f"  Avg nearest-neighbour distance: {results['avg_nn_distance']:.3f}")
    print(f"  Alignment score (0-1): {results['alignment_score']:.3f}")
