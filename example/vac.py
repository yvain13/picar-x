#!/usr/bin/env python3
"""
Kuchi Car - Face Tracking + Voice Assistant + n8n Tools
=========================================================
Combines:
- Face tracking with camera servo control
- Voice assistant with wake word detection
- OLED eye animations
- Full body actions from preset_actions
- n8n workflow tools (news, Jira, ServiceNow)
- Ultrasonic sensor safety

Author: Tushar
Usage: sudo python3 vac.py
Stop: Ctrl+C
"""

import sys
sys.path.insert(0, '/home/kuchi/picar-x')

from picarx import Picarx
from picarx.llm import OpenAI as LLM
from picarx.stt import STT
from picarx.tts import Piper as TTS
from picarx.preset_actions import ActionFlow, actions_dict, sounds_dict
from vilib import Vilib
from secret import OPENAI_API_KEY as API_KEY

import requests
import json
import time
import threading
import random


# ============================================================
# N8N TOOL - Webhook Integration
# ============================================================
class N8NTool:
    """n8n workflow tool for external integrations"""
    
    def __init__(self, webhook_url="https://yajna.app.n8n.cloud/webhook/1262a53c-94d4-4184-a864-ec8c55ab9799"):
        self.webhook_url = webhook_url
        self.headers = {"Content-Type": "application/json"}
        self.last_result = None
    
    def call_workflow(self, workflow_name: str, data: str, params: dict = None) -> dict:
        if params is None:
            params = {}
        
        payload = {
            "name": "My Workflow",
            "data": data,
            "params": params
        }
        
        try:
            print(f"🔗 Calling n8n workflow: {workflow_name}")
            print(f"   Data: {data}")
            
            response = requests.post(
                self.webhook_url, 
                json=payload, 
                headers=self.headers,
                timeout=30
            )
            
            if response.status_code == 200:
                try:
                    result = response.json()
                    self.last_result = result
                    return {
                        "success": True,
                        "data": result,
                        "message": "Workflow executed successfully"
                    }
                except json.JSONDecodeError:
                    self.last_result = response.text
                    return {
                        "success": True,
                        "data": response.text,
                        "message": "Workflow executed (text response)"
                    }
            else:
                return {
                    "success": False,
                    "data": None,
                    "message": f"Workflow failed with status {response.status_code}"
                }
                
        except requests.exceptions.Timeout:
            return {
                "success": False,
                "data": None,
                "message": "Workflow timed out"
            }
        except requests.exceptions.RequestException as e:
            return {
                "success": False,
                "data": None,
                "message": f"Request error: {str(e)}"
            }
    
    def get_news(self, topic: str = "latest") -> dict:
        return self.call_workflow(
            workflow_name="get_news",
            data=f"get latest news about {topic}",
            params={"topic": topic}
        )
    
    def create_jira_ticket(self, summary: str, description: str = "", project: str = "default") -> dict:
        return self.call_workflow(
            workflow_name="create_jira",
            data=f"create jira ticket: {summary}",
            params={
                "summary": summary,
                "description": description,
                "project": project
            }
        )
    
    def create_servicenow_change(self, short_description: str, description: str = "", priority: str = "normal") -> dict:
        return self.call_workflow(
            workflow_name="create_servicenow_change",
            data=f"create change request: {short_description}",
            params={
                "short_description": short_description,
                "description": description,
                "priority": priority
            }
        )
    
    def extract_readable_result(self, result: dict) -> str:
        if not result.get("success"):
            return result.get("message", "The workflow failed.")
        
        data = result.get("data", {})
        
        if isinstance(data, str):
            return data
        
        if isinstance(data, list) and len(data) > 0:
            if isinstance(data[0], dict) and "output" in data[0]:
                return data[0]["output"]
            return " ".join([str(item) for item in data[:3]])
        
        if isinstance(data, dict):
            for key in ["output", "result", "message", "text", "content", "news"]:
                if key in data:
                    return str(data[key])
            if data:
                return str(list(data.values())[0])
        
        return "I got a response but couldn't parse it."


n8n_tool = N8NTool()


# ============================================================
# OLED EYES - Improved Version with Better Error Handling
# ============================================================
eyes = None
EYES_LOCK = threading.Lock()  # Lock to prevent concurrent drawing

try:
    from luma.core.interface.serial import i2c
    from luma.core.render import canvas
    from luma.oled.device import ssd1306
    
    class SimpleOLEDEyes:
        """OLED eyes for the robot with thread-safe drawing"""
        
        def __init__(self, port=1, address=0x3C):
            self.device = None
            self.enabled = False
            self.lock = threading.Lock()
            self.current_expression = "normal"
            
            try:
                serial = i2c(port=port, address=address)
                self.device = ssd1306(serial)
                self.enabled = True
                self.width = 128
                self.height = 64
                
                self.eye_width = 35
                self.eye_height = 25
                self.eye_radius = 8
                self.left_eye_x = 12
                self.right_eye_x = 81
                self.eye_y = 8
                self.mouth_y = 48
                
                print("✓ OLED Eyes initialized")
            except Exception as e:
                print(f"⚠ OLED not available: {e}")
                self.enabled = False
        
        def is_enabled(self):
            return self.enabled and self.device is not None
        
        def _safe_draw(self, draw_func):
            """Thread-safe drawing wrapper"""
            if not self.is_enabled():
                return
            with self.lock:
                try:
                    draw_func()
                except Exception as e:
                    print(f"OLED draw error: {e}")
        
        def clear(self):
            if not self.is_enabled():
                return
            def _draw():
                with canvas(self.device) as draw:
                    pass
            self._safe_draw(_draw)
        
        def _draw_rounded_rect(self, draw, x, y, width, height, radius, fill="white"):
            radius = min(radius, width // 2, height // 2)
            draw.rectangle([x + radius, y, x + width - radius, y + height], fill=fill)
            draw.rectangle([x, y + radius, x + width, y + height - radius], fill=fill)
            draw.ellipse([x, y, x + radius * 2, y + radius * 2], fill=fill)
            draw.ellipse([x + width - radius * 2, y, x + width, y + radius * 2], fill=fill)
            draw.ellipse([x, y + height - radius * 2, x + radius * 2, y + height], fill=fill)
            draw.ellipse([x + width - radius * 2, y + height - radius * 2, x + width, y + height], fill=fill)
        
        def _draw_mouth(self, draw, expression="smile"):
            center_x = self.width // 2
            if expression == "smile":
                draw.arc([center_x - 10, self.mouth_y - 4, center_x + 10, self.mouth_y + 6],
                        start=0, end=180, fill="white", width=2)
            elif expression == "neutral":
                draw.line([center_x - 10, self.mouth_y, center_x + 10, self.mouth_y],
                         fill="white", width=2)
            elif expression == "open":
                draw.ellipse([center_x - 8, self.mouth_y - 5, center_x + 8, self.mouth_y + 5],
                            outline="white", fill="white")
            elif expression == "sad":
                draw.arc([center_x - 10, self.mouth_y - 2, center_x + 10, self.mouth_y + 8],
                        start=180, end=360, fill="white", width=2)
        
        def normal(self, duration=0):
            if not self.is_enabled():
                return
            self.current_expression = "normal"
            def _draw():
                with canvas(self.device) as draw:
                    self._draw_rounded_rect(draw, self.left_eye_x, self.eye_y,
                                           self.eye_width, self.eye_height, self.eye_radius)
                    self._draw_rounded_rect(draw, self.right_eye_x, self.eye_y,
                                           self.eye_width, self.eye_height, self.eye_radius)
                    self._draw_mouth(draw, "smile")
            self._safe_draw(_draw)
            if duration > 0:
                time.sleep(duration)
        
        def blink(self, times=1, speed=0.1):
            if not self.is_enabled():
                return
            for _ in range(times):
                def _draw_closed():
                    with canvas(self.device) as draw:
                        self._draw_rounded_rect(draw, self.left_eye_x, 
                                               self.eye_y + self.eye_height - 4,
                                               self.eye_width, 4, 2)
                        self._draw_rounded_rect(draw, self.right_eye_x,
                                               self.eye_y + self.eye_height - 4,
                                               self.eye_width, 4, 2)
                        self._draw_mouth(draw, "smile")
                self._safe_draw(_draw_closed)
                time.sleep(speed)
                self.normal()
                time.sleep(speed * 2)
        
        def happy(self, duration=0):
            if not self.is_enabled():
                return
            self.current_expression = "happy"
            def _draw():
                with canvas(self.device) as draw:
                    # Happy arc eyes (^_^)
                    draw.arc([self.left_eye_x, self.eye_y,
                             self.left_eye_x + self.eye_width, self.eye_y + self.eye_height * 2],
                            start=180, end=360, fill="white", width=3)
                    draw.arc([self.right_eye_x, self.eye_y,
                             self.right_eye_x + self.eye_width, self.eye_y + self.eye_height * 2],
                            start=180, end=360, fill="white", width=3)
                    # Big smile
                    draw.arc([self.width // 2 - 15, self.mouth_y - 10,
                             self.width // 2 + 15, self.mouth_y + 10],
                            start=0, end=180, fill="white", width=2)
            self._safe_draw(_draw)
            if duration > 0:
                time.sleep(duration)
        
        def thinking(self, duration=0):
            if not self.is_enabled():
                return
            self.current_expression = "thinking"
            def _draw():
                with canvas(self.device) as draw:
                    # Eyes looking up-right
                    self._draw_rounded_rect(draw, self.left_eye_x + 5, self.eye_y - 5,
                                           self.eye_width, self.eye_height, self.eye_radius)
                    self._draw_rounded_rect(draw, self.right_eye_x + 5, self.eye_y - 5,
                                           self.eye_width, self.eye_height, self.eye_radius)
                    self._draw_mouth(draw, "neutral")
            self._safe_draw(_draw)
            if duration > 0:
                time.sleep(duration)
        
        def surprised(self, duration=0):
            """Surprised expression - wide open eyes and mouth"""
            if not self.is_enabled():
                return
            self.current_expression = "surprised"
            print("👀 Eyes: SURPRISED!")  # Debug print
            def _draw():
                with canvas(self.device) as draw:
                    # Wide open circular eyes
                    center_x = self.left_eye_x + self.eye_width // 2
                    center_y = self.eye_y + self.eye_height // 2
                    draw.ellipse([center_x - 18, center_y - 18, center_x + 18, center_y + 18],
                                outline="white", fill="white")
                    center_x = self.right_eye_x + self.eye_width // 2
                    draw.ellipse([center_x - 18, center_y - 18, center_x + 18, center_y + 18],
                                outline="white", fill="white")
                    # Open mouth (O shape)
                    self._draw_mouth(draw, "open")
            self._safe_draw(_draw)
            if duration > 0:
                time.sleep(duration)
        
        def sad(self, duration=0):
            if not self.is_enabled():
                return
            self.current_expression = "sad"
            def _draw():
                with canvas(self.device) as draw:
                    # Droopy smaller eyes
                    self._draw_rounded_rect(draw, self.left_eye_x + 5, self.eye_y + 8,
                                           self.eye_width - 10, self.eye_height - 8, 5)
                    self._draw_rounded_rect(draw, self.right_eye_x + 5, self.eye_y + 8,
                                           self.eye_width - 10, self.eye_height - 8, 5)
                    self._draw_mouth(draw, "sad")
            self._safe_draw(_draw)
            if duration > 0:
                time.sleep(duration)
        
        def angry(self, duration=0):
            if not self.is_enabled():
                return
            self.current_expression = "angry"
            def _draw():
                with canvas(self.device) as draw:
                    # Angled angry eyes
                    points_left = [
                        (self.left_eye_x, self.eye_y + 10),
                        (self.left_eye_x + self.eye_width, self.eye_y),
                        (self.left_eye_x + self.eye_width, self.eye_y + 18),
                        (self.left_eye_x, self.eye_y + 22)
                    ]
                    draw.polygon(points_left, outline="white", fill="white")
                    
                    points_right = [
                        (self.right_eye_x, self.eye_y),
                        (self.right_eye_x + self.eye_width, self.eye_y + 10),
                        (self.right_eye_x + self.eye_width, self.eye_y + 22),
                        (self.right_eye_x, self.eye_y + 18)
                    ]
                    draw.polygon(points_right, outline="white", fill="white")
                    self._draw_mouth(draw, "neutral")
            self._safe_draw(_draw)
            if duration > 0:
                time.sleep(duration)
        
        def tracking(self, x_offset=0, y_offset=0):
            """Eyes that follow face position"""
            if not self.is_enabled():
                return
            x_offset = max(-10, min(10, x_offset))
            y_offset = max(-8, min(8, y_offset))
            
            def _draw():
                with canvas(self.device) as draw:
                    self._draw_rounded_rect(draw, self.left_eye_x + x_offset, self.eye_y + y_offset,
                                           self.eye_width, self.eye_height, self.eye_radius)
                    self._draw_rounded_rect(draw, self.right_eye_x + x_offset, self.eye_y + y_offset,
                                           self.eye_width, self.eye_height, self.eye_radius)
                    self._draw_mouth(draw, "smile")
            self._safe_draw(_draw)
        
        def startup_animation(self):
            if not self.is_enabled():
                return
            print("👀 Eyes: Startup animation")
            self.clear()
            time.sleep(0.3)
            self.normal()
            time.sleep(0.3)
            self.blink(times=2)
            self.happy(duration=0.5)
            self.normal()
        
        def sleep_animation(self):
            if not self.is_enabled():
                return
            print("👀 Eyes: Sleep animation")
            self.blink(times=1, speed=0.3)
            self.clear()
        
        def test_all_expressions(self):
            """Test all eye expressions"""
            if not self.is_enabled():
                print("Eyes not enabled!")
                return
            
            print("Testing all eye expressions...")
            
            print("  Normal...")
            self.normal(duration=1)
            
            print("  Happy...")
            self.happy(duration=1)
            
            print("  Sad...")
            self.sad(duration=1)
            
            print("  Angry...")
            self.angry(duration=1)
            
            print("  Surprised...")
            self.surprised(duration=1)
            
            print("  Thinking...")
            self.thinking(duration=1)
            
            print("  Blinking...")
            self.blink(times=3)
            
            print("  Back to normal...")
            self.normal()
            
            print("Eye test complete!")
    
    eyes = SimpleOLEDEyes()
    
except ImportError as e:
    print(f"⚠ OLED libraries not available: {e}")


# ============================================================
# CONFIGURATION
# ============================================================
NAME = "Kuchi"
TOO_CLOSE = 15
WITH_IMAGE = True

TTS_MODEL = "en_US-ryan-low"
STT_LANGUAGE = "en-us"

WAKE_ENABLE = True
WAKE_WORD = ["hey kuchi", "hello"]
ANSWER_ON_WAKE = "Hi Master!"
WELCOME = f"Hi, I'm {NAME}. I can track your face, chat with you, and fetch information. Say hey kuchi to talk!"

FACE_TRACK_ENABLED = True
FACE_TRACK_SPEED = 0.05

# Ultrasonic settings
ULTRASONIC_ENABLED = False  # Set to True to enable ultrasonic monitoring

N8N_TOOLS = """
- GET_NEWS: Get latest news. Usage: TOOL: GET_NEWS topic_name
- CREATE_JIRA: Create a Jira ticket. Usage: TOOL: CREATE_JIRA ticket_summary
- CREATE_SERVICENOW: Create ServiceNow change request. Usage: TOOL: CREATE_SERVICENOW change_description
"""

INSTRUCTIONS = f"""
Your name is {NAME}.
You are a smart robot car with face tracking and external tool capabilities.

## Your Hardware Features:
- 4 wheels with rear-wheel drive
- Camera on 2-axis gimbal (pan/tilt)
- Speaker and microphone
- Ultrasonic distance sensor
- OLED display for eye expressions

## Physical Actions You Can Perform:
{list(actions_dict.keys())}

## Sound Effects:
{list(sounds_dict.keys())}

## External Tools (n8n workflows):
{N8N_TOOLS}

## Response Format:
You must respond in ONE of these formats:

### For regular responses with actions:
RESPONSE_TEXT
ACTIONS: action1, action2

### For tool requests:
RESPONSE_TEXT
TOOL: TOOL_NAME parameter

## Examples:

User: "What's the latest tech news?"
Response: "Let me fetch the latest tech news for you!"
TOOL: GET_NEWS technology

User: "Create a Jira ticket for fixing the login bug"
Response: "I'll create that Jira ticket right away!"
TOOL: CREATE_JIRA Fix login bug on production

User: "Create a change request for server maintenance"
Response: "Creating a ServiceNow change request for you!"
TOOL: CREATE_SERVICENOW Server maintenance window scheduled

User: "Hello!"
Response: "Hey there! Great to see you!"
ACTIONS: wave hands, nod

User: "Dance for me"
Response: "Watch my moves!"
ACTIONS: twist body, celebrate

## Style:
- Keep responses short and friendly (1-2 sentences)
- Be cheerful and playful
- Use tools when user asks for news, tickets, or change requests
- Use physical actions to express yourself
"""


# ============================================================
# FACE TRACKING VOICE ASSISTANT CLASS
# ============================================================
class FaceTrackingAssistant:
    """Combined Face Tracking + Voice Assistant with n8n Tools"""
    
    def __init__(self):
        print("\n" + "="*50)
        print("  KUCHI CAR - Face Tracking Voice Assistant")
        print("  With n8n Tool Integration!")
        print("="*50 + "\n")
        
        print("Initializing PiCar-X...")
        self.car = Picarx()
        self.car.set_cam_pan_angle(0)
        self.car.set_cam_tilt_angle(0)
        
        print("Initializing ActionFlow...")
        self.action_flow = ActionFlow(self.car)
        
        print("Initializing LLM...")
        self.llm = LLM(api_key=API_KEY, model="gpt-4o-mini")
        self.llm.set_instructions(INSTRUCTIONS)
        
        print("Initializing TTS/STT...")
        self.tts = TTS(model=TTS_MODEL)
        self.stt = STT(language=STT_LANGUAGE)
        self.stt.set_wake_words(WAKE_WORD)
        
        print("Initializing n8n Tool...")
        self.n8n = n8n_tool
        
        self.running = False
        self.face_tracking_active = FACE_TRACK_ENABLED
        self.talking = False
        self.x_angle = 0
        self.y_angle = 0
        self.last_face_time = 0
        self.face_detected = False
        
        # Test eyes on startup
        if eyes and eyes.is_enabled():
            print("Testing OLED eyes...")
            eyes.startup_animation()
        
        print("\n✓ Initialization complete!")
        print(f"  Wake words: {WAKE_WORD}")
        print(f"  Face tracking: {'ON' if FACE_TRACK_ENABLED else 'OFF'}")
        print(f"  Ultrasonic: {'ON' if ULTRASONIC_ENABLED else 'OFF'}")
        print(f"  Available actions: {list(actions_dict.keys())}")
        print(f"  n8n tools: GET_NEWS, CREATE_JIRA, CREATE_SERVICENOW")
        print("  Press Ctrl+C to stop")
        print("="*50 + "\n")
    
    def clamp(self, value, min_val, max_val):
        return max(min(value, max_val), min_val)
    
    def start_camera(self):
        print("Starting camera...")
        Vilib.camera_start(vflip=False, hflip=False)
        Vilib.display(local=False, web=True)
        Vilib.face_detect_switch(True)
        print("✓ Camera started!")
        print("  Web view: http://<your-pi-ip>:9000/mjpg")
    
    def update_face_tracking(self):
        if not self.face_tracking_active or self.talking:
            return
        
        face_count = Vilib.detect_obj_parameter['human_n']
        
        if face_count > 0:
            self.face_detected = True
            self.last_face_time = time.time()
            
            coord_x = Vilib.detect_obj_parameter['human_x']
            coord_y = Vilib.detect_obj_parameter['human_y']

            self.x_angle += (coord_x * 10 / 640) - 5
            self.x_angle = self.clamp(self.x_angle, -35, 35)

            self.y_angle -= (coord_y * 10 / 480) - 5
            self.y_angle = self.clamp(self.y_angle, -35, 35)
            
            x_offset = (coord_x - 320) / 320
            y_offset = (coord_y - 240) / 240
            
            self.car.set_cam_pan_angle(self.x_angle)
            self.car.set_cam_tilt_angle(self.y_angle)
            
            # Only update eyes if not in special expression
            if eyes and eyes.is_enabled() and eyes.current_expression == "normal":
                eye_x = int(x_offset * 10)
                eye_y = int(y_offset * 8)
                eyes.tracking(eye_x, eye_y)
        else:
            self.face_detected = False
            if time.time() - self.last_face_time > 2:
                self.x_angle *= 0.95
                self.y_angle *= 0.95
                if abs(self.x_angle) < 1:
                    self.x_angle = 0
                if abs(self.y_angle) < 1:
                    self.y_angle = 0
                self.car.set_cam_pan_angle(self.x_angle)
                self.car.set_cam_tilt_angle(self.y_angle)
                
                if eyes and eyes.is_enabled() and eyes.current_expression == "normal":
                    eyes.normal()
    
    def check_ultrasonic(self):
        distance = self.car.get_distance()
        if distance < TOO_CLOSE and distance > 0:
            print(f"⚠ Too close: {distance}cm")
            if eyes and eyes.is_enabled():
                eyes.surprised(duration=0.5)  # Show surprised for 0.5s
            self.action_flow.add_action('backward')
            return True, distance
        return False, distance
    
    def listen(self):
        if eyes and eyes.is_enabled():
            eyes.normal()
            eyes.blink(times=1)
        
        print("🎤 Listening...")
        result = ""
        for partial in self.stt.listen(stream=True):
            if not self.running:
                break
            if partial["done"]:
                result = partial["final"]
                print(f"   Heard: {result}")
            else:
                print(f"   ... {partial['partial']}", end="\r")
        
        return result
    
    def think(self, text):
        if eyes and eyes.is_enabled():
            eyes.thinking()
        
        print(f"🤔 Thinking about: {text}")
        
        image_path = None
        if WITH_IMAGE:
            try:
                image_path = '/tmp/kuchi_capture.jpg'
                Vilib.take_photo('kuchi_capture', '/tmp')
            except Exception as e:
                print(f"   Could not capture image: {e}")
                image_path = None
        
        response = ""
        try:
            for chunk in self.llm.prompt(text, image_path=image_path, stream=True):
                if not self.running:
                    break
                if chunk:
                    print(chunk, end="", flush=True)
                    response += chunk
        except Exception as e:
            print(f"   LLM error: {e}")
            response = "Sorry, I had trouble thinking about that.\nACTIONS: shake head"
        print()
        
        return response.strip()
    
    def parse_response(self, text):
        lines = text.strip().split('\n')
        
        response_text = ""
        actions = []
        tool_call = None
        
        for line in lines:
            line = line.strip()
            if line.startswith('ACTIONS:'):
                actions_str = line.replace('ACTIONS:', '').strip()
                if actions_str:
                    actions = [a.strip() for a in actions_str.split(',')]
            elif line.startswith('TOOL:'):
                tool_str = line.replace('TOOL:', '').strip()
                parts = tool_str.split(' ', 1)
                tool_name = parts[0].upper()
                tool_param = parts[1] if len(parts) > 1 else ""
                tool_call = (tool_name, tool_param)
            else:
                if response_text:
                    response_text += " " + line
                else:
                    response_text = line
        
        return response_text.strip(), actions, tool_call
    
    def execute_tool(self, tool_name: str, tool_param: str) -> str:
        print(f"🔧 Executing tool: {tool_name} with param: {tool_param}")
        
        if eyes and eyes.is_enabled():
            eyes.thinking()
        
        result = None
        
        if tool_name == "GET_NEWS":
            result = self.n8n.get_news(tool_param or "latest")
        elif tool_name == "CREATE_JIRA":
            result = self.n8n.create_jira_ticket(tool_param or "New ticket")
        elif tool_name == "CREATE_SERVICENOW":
            result = self.n8n.create_servicenow_change(tool_param or "Change request")
        else:
            return f"Unknown tool: {tool_name}"
        
        readable = self.n8n.extract_readable_result(result)
        
        if result.get("success"):
            print(f"✓ Tool succeeded: {readable[:100]}...")
            if eyes and eyes.is_enabled():
                eyes.happy(duration=0.5)
        else:
            print(f"✗ Tool failed: {readable}")
            if eyes and eyes.is_enabled():
                eyes.sad(duration=0.5)
        
        return readable
    
    def say(self, text):
        if eyes and eyes.is_enabled():
            eyes.happy()
        
        print(f"🔊 Saying: {text}")
        self.tts.say(text)
        
        if eyes and eyes.is_enabled():
            eyes.normal()
    
    def do_actions(self, actions):
        if actions:
            print(f"🎬 Doing actions: {actions}")
            for action in actions:
                action = action.strip().lower()
                if action:
                    self.action_flow.add_action(action)
            self.action_flow.wait_actions_done()
    
    def face_tracking_loop(self):
        print("👀 Face tracking started")
        while self.running:
            try:
                self.update_face_tracking()
                time.sleep(FACE_TRACK_SPEED)
            except Exception as e:
                print(f"Face tracking error: {e}")
                time.sleep(0.1)
    
    def ultrasonic_loop(self):
        print("📏 Ultrasonic monitoring started")
        while self.running:
            try:
                too_close, distance = self.check_ultrasonic()
                if too_close:
                    self.say(f"Whoa! You're only {int(distance)} centimeters away!")
                time.sleep(0.2)
            except Exception as e:
                time.sleep(0.2)
    
    def idle_animation_loop(self):
        last_blink = time.time()
        blink_interval = random.randint(3, 8)
        
        while self.running:
            try:
                # Only blink if in normal expression and not talking
                if (eyes and eyes.is_enabled() and 
                    not self.talking and 
                    eyes.current_expression == "normal"):
                    
                    if time.time() - last_blink > blink_interval:
                        eyes.blink(times=1, speed=0.1)
                        last_blink = time.time()
                        blink_interval = random.randint(3, 8)
                time.sleep(0.5)
            except:
                time.sleep(0.5)
    
    def main_loop(self):
        self.action_flow.start()
        
        self.talking = True
        self.say(WELCOME)
        self.do_actions(['wave hands'])
        self.talking = False
        
        while self.running:
            try:
                if WAKE_ENABLE:
                    self.stt.start_listening_wake_words()
                
                while self.running:
                    if WAKE_ENABLE and self.stt.is_waked():
                        self.stt.stop_listening()
                        
                        self.talking = True
                        
                        if eyes and eyes.is_enabled():
                            eyes.happy()
                        
                        self.say(ANSWER_ON_WAKE)
                        self.do_actions(['nod'])
                        
                        message = self.listen()
                        
                        if message:
                            if self.face_detected:
                                message = f"<<Face detected>> {message}"
                            
                            full_response = self.think(message)
                            response_text, actions, tool_call = self.parse_response(full_response)
                            
                            if response_text:
                                self.say(response_text)
                            
                            if tool_call:
                                tool_name, tool_param = tool_call
                                tool_result = self.execute_tool(tool_name, tool_param)
                                
                                if tool_result:
                                    self.say(tool_result)
                            
                            if actions:
                                self.do_actions(actions)
                        
                        self.talking = False
                        break
                    
                    time.sleep(0.01)
                
                if WAKE_ENABLE:
                    self.stt.stop_listening()
                
                time.sleep(0.5)
                
            except Exception as e:
                print(f"Main loop error: {e}")
                import traceback
                traceback.print_exc()
                self.talking = False
                time.sleep(1)
    
    def run(self):
        self.running = True
        
        try:
            self.start_camera()
            
            face_thread = threading.Thread(target=self.face_tracking_loop, daemon=True)
            face_thread.start()
            
            # Only start ultrasonic if enabled
            if ULTRASONIC_ENABLED:
                ultrasonic_thread = threading.Thread(target=self.ultrasonic_loop, daemon=True)
                ultrasonic_thread.start()
            
            idle_thread = threading.Thread(target=self.idle_animation_loop, daemon=True)
            idle_thread.start()
            
            self.main_loop()
            
        except KeyboardInterrupt:
            print("\n\n🛑 Shutting down...")
        except Exception as e:
            print(f"Error: {e}")
            import traceback
            traceback.print_exc()
        finally:
            self.stop()
    
    def stop(self):
        print("Stopping...")
        self.running = False
        
        self.action_flow.stop()
        
        self.car.set_cam_pan_angle(0)
        self.car.set_cam_tilt_angle(0)
        self.car.stop()
        
        try:
            Vilib.camera_close()
        except:
            pass
        
        try:
            self.stt.close()
        except:
            pass
        
        if eyes and eyes.is_enabled():
            eyes.sleep_animation()
        
        print("👋 Goodbye!")


# ============================================================
# MAIN
# ============================================================
if __name__ == "__main__":
    # Quick test mode for eyes
    if len(sys.argv) > 1 and sys.argv[1] == "--test-eyes":
        print("Running eye test mode...")
        if eyes and eyes.is_enabled():
            eyes.test_all_expressions()
        else:
            print("Eyes not available!")
        sys.exit(0)
    
    assistant = FaceTrackingAssistant()
    assistant.run()