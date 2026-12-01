"""Boids GUI application using tkinter."""
import math
import os
import sys

# Ensure we can import the boids package
project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if project_root not in sys.path:
    sys.path.insert(0, project_root)

import time
import tkinter as tk
from boids.sim import Flock, WORLD_WIDTH, WORLD_HEIGHT, MAX_SPEED, OBSTACLE_RADIUS


class BoidDrawer:
    """Draw a single boid as a triangle pointing along its velocity."""

    def __init__(self, surface, boid):
        self.surface = surface
        self.boid = boid
        # Calculate scale so 60 boids fit well on the canvas
        # Make each boid roughly 5 pixels in size
        self.scale = MAX_SPEED / (300 / 30)  # ~10 px per max speed unit

    def draw(self):
        """Draw triangle at boid position pointing along velocity."""
        pos_x, pos_y = self.boid.pos
        vx, vy = self.boid.vel
        
        if vx == 0 and vy == 0:
            return None
            
        scale = 8  # triangle length in pixels
        
        # Draw triangle with vertex pointing in velocity direction
        angle = math.atan2(vy, vx)
        
        # Triangle center at boid position
        points = [
            (pos_x, pos_y),  # Center point (vertex)
            (pos_x - scale * math.cos(angle + math.pi / 6),
             pos_y - scale * math.sin(angle + math.pi / 6)),
            (pos_x - scale * math.cos(angle - math.pi / 6),
             pos_y - scale * math.sin(angle - math.pi / 6))
        ]
        
        return points


class BoidsApp:
    """Main application window for the boids simulation."""

    def __init__(self):
        self.root = tk.Tk()
        self.root.title("Boids Flocking Demo")
        self.root.geometry(f"{WORLD_WIDTH}x{WORLD_HEIGHT}")
        
        # Canvas with padding
        self.canvas = tk.Canvas(self.root, width=WORLD_WIDTH, height=WORLD_HEIGHT,
                                bg='black', highlightthickness=0)
        self.canvas.pack(fill=tk.BOTH, expand=True)
        
        self.flock = Flock(n_boids=60)
        self.boid_drawers = {}
        for boid in self.flock.boids:
            self.boid_drawers[boid] = BoidDrawer(self.canvas, boid)
        
        self.running = True
        self.paused = False
        
        # Create labels for rule toggles (1, 2, 3)
        self.setup_keyboard_handlers()

    def setup_keyboard_handlers(self):
        """Set up keyboard input handlers."""
        self.root.bind('<KeyPress>', self.on_key_press)

    def on_key_press(self, event):
        """Handle key press events."""
        if event.char == '1':
            self.flock.separation_enabled = not self.flock.separation_enabled
        elif event.char == '2':
            self.flock.alignment_enabled = not self.flock.alignment_enabled
        elif event.char == '3':
            self.flock.cohesion_enabled = not self.flock.cohesion_enabled
        elif event.keysym == 'space':
            self.paused = not self.paused

    def draw(self):
        """Clear canvas and redraw all boids."""
        self.canvas.delete("all")
        for obs in self.flock.obstacles:
            r = obs['radius']
            self.canvas.create_oval(obs['x'] - r, obs['y'] - r, obs['x'] + r, obs['y'] + r, outline='gray40')
        for drawer in self.boid_drawers.values():
            points = drawer.draw()
            if points:
                self.canvas.create_polygon(*points, fill='lightgreen')

    def update_and_draw(self):
        """Update simulation and draw if running."""
        if not self.paused:
            self.flock.update()
            for boid in self.flock.boids:
                boid.wrap_position()
        self.draw()

    def run(self, fps=30):
        """Animate with Tk's timer. A plain `while True` loop never lets Tk draw the window."""
        delay = max(1, 1000 // fps)

        def tick():
            self.update_and_draw()
            self.root.after(delay, tick)

        tick()
        self.root.lift()  # macOS opens Tk windows behind the terminal otherwise
        self.root.attributes('-topmost', True)
        self.root.after(500, lambda: self.root.attributes('-topmost', False))
        self.root.mainloop()

    def on_click(self, event):
        """Handle mouse click to add obstacle."""
        # Check if click is within canvas bounds
        x, y = event.x, event.y
        if 0 <= x < WORLD_WIDTH and 0 <= y < WORLD_HEIGHT:
            self.flock.obstacles.append({
                'x': x,
                'y': y,
                'radius': OBSTACLE_RADIUS
            })
    
    def setup_mouse_handler(self):
        """Set up mouse click handler for adding obstacles."""
        self.canvas.bind('<Button-1>', self.on_click)


def main():
    app = BoidsApp()
    app.setup_mouse_handler()
    app.run(fps=30)


if __name__ == "__main__":
    main()
