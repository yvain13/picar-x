from picarx import Picarx
from time import sleep
from vilib import Vilib

px = Picarx()

def clamp_number(num, a, b):
    return max(min(num, max(a, b)), min(a, b))

# Start camera
print("Starting camera...")
Vilib.camera_start(vflip=False, hflip=False)
Vilib.display(local=False, web=True)
Vilib.face_detect_switch(True)
print("Camera started!")
print("View at: http://10.0.0.60:9000/mjpg")

x_angle = 0
y_angle = 0

# Reset camera position
px.set_cam_pan_angle(0)
px.set_cam_tilt_angle(0)

try:
    while True:
        # Check if face detected
        face_count = Vilib.detect_obj_parameter['human_n']
        
        if face_count > 0:
            coordinate_x = Vilib.detect_obj_parameter['human_x']
            coordinate_y = Vilib.detect_obj_parameter['human_y']
            
            print(f"Face detected at: x={coordinate_x}, y={coordinate_y}")

            # Calculate new angles
            x_angle += (coordinate_x * 10 / 640) - 5
            x_angle = clamp_number(x_angle, -35, 35)
            
            y_angle -= (coordinate_y * 10 / 480) - 5
            y_angle = clamp_number(y_angle, -35, 35)
            
            # Move servos
            px.set_cam_pan_angle(x_angle)
            px.set_cam_tilt_angle(y_angle)
        
        sleep(0.05)

except KeyboardInterrupt:
    print("\nStopping...")

finally:
    px.set_cam_pan_angle(0)
    px.set_cam_tilt_angle(0)
    px.stop()
    Vilib.camera_close()
    print("Done!")