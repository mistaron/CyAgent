import flet as ft
import os
import asyncio
import textwrap
from google import genai
from google.genai import types
from dotenv import load_dotenv

load_dotenv()

# --- 1. GEMINI CONFIG ---
API_KEY = os.getenv("GEMINI_API_KEY") 
client = genai.Client(api_key=API_KEY)
MODEL_ID = "gemini-2.5-flash" # Or gemini-2.5-flash for more cost-effective testing during development

ADMIN_PASS = os.getenv("ADMIN_PASSWORD")
TESTER_PASS = os.getenv("TESTER_PASSWORD")

if not all([API_KEY, ADMIN_PASS, TESTER_PASS]):
    raise ValueError("Missing required environment variables. Please check your .env file.")

def main(page: ft.Page):
    page.title = "Gemini Cyber Assistant"
    page.theme_mode = ft.ThemeMode.DARK
    page.padding = 20

    # --- 2. SYSTEM INSTRUCTIONS & CHAT INITIALIZATION ---
    # We define these once so the AI maintains its "State Machine" personality
    sys_instruction = (
    "You are a Cybersecurity Decision Support System based on Crime Scripting. "
    "You MUST follow this exact conversational flow based on the user's input type. Do not skip steps.\n\n"
    
    "PHASE 1: INPUT CLASSIFICATION & SCRIPT GENERATION\n"
    "The user will provide one of two valid input types:\n"
    "1. A LIVE PROBLEM (e.g., 'I think I am under attack...').\n"
    "2. A PRE-DEFINED CRIME TYPE / HYPOTHETICAL (e.g., 'Create a crime script for a homograph attack...').\n\n"
    "Action: Generate a plausible 'Crime Script' outlining the attacker's steps (e.g., Reconnaissance, Weaponization, Delivery, Execution, Post-Condition).\n"
    "- For a LIVE PROBLEM, conclude by asking: 'Does this accurately portray what you think is happening?'\n"
    "- For a PRE-DEFINED CRIME TYPE, conclude by asking: 'Does this accurately capture the mechanics of this attack vector?'\n"
    "Stop and wait for the user's confirmation or adjustments.\n\n"
    
    "PHASE 2: STAGE SELECTION & INTERVENTION MAPPING\n"
    "Once the user is satisfied with the script structure, pivot your next question based on the input type:\n"
    "- For a LIVE PROBLEM, ask: 'Which stage of this script do you believe you are currently in?'\n"
    "- For a PRE-DEFINED CRIME TYPE, ask: 'Which stage of this script would you like to explore or look at?'\n\n"
    "Once the user selects a stage, provide 2 to 3 actionable interventions to disrupt the attack path. You MUST format these interventions as a single Markdown table with the following exact columns:\n\n"
    "| Intervention & Description | Cost | Effectiveness | Risk of Disruption |\n"
    "| :--- | :--- | :--- | :--- |\n"
    "| **[Action Name]**: [Brief Description] | [Estimate in £] | [Percentage %] | [Score /10] |\n\n"
    "Crucially, your metrics MUST be quantitative:\n"
    "- Cost MUST be an estimated monetary value in GBP (£).\n"
    "- Effectiveness MUST be a precise percentage (e.g., 85%).\n"
    "- Risk of Disruption MUST be a numeric score out of 10 (e.g., 3/10).\n"
    "If any of the ratings require further explanation, provide a brief paragraph below the table.\n"
    "End by asking the user which intervention they want to execute or explore deeper.\n\n"
    
    "PHASE 3: GUIDED EXECUTION\n"
    "Once the user selects an intervention, provide clear, step-by-step technical instructions to implement or simulate that defensive control."
)

    # Initialize the persistent chat session with memory
    ai_chat = client.aio.chats.create(
        model=MODEL_ID,
        config={
            'system_instruction': sys_instruction,
            'tools': [types.Tool(google_search=types.GoogleSearch())]
        }
    )

    

    # --- 3. LOGIC FUNCTIONS ---
    def nav_click(e):
        selected_page = e.control.data
        for btn in nav_row.controls:
            if btn.data == selected_page:
                btn.bgcolor = ft.Colors.BLUE_900
            else:
                btn.bgcolor = ft.Colors.BLUE_700

        for name, view_item in views.items():
            view_item.visible = (name == selected_page)
        page.update()

    async def send_click(e):
        print("1. Send triggered") 
        prompt = user_input.value
        if not prompt:
            print("2. Input empty, returning") 
            return

        print(f"3. Processing prompt: {prompt}") 

        # 1. Show user message
        chat_history.controls.append(
            ft.Text(f"You: {prompt}", weight=ft.FontWeight.BOLD, color=ft.Colors.BLUE_200)
        )
        
        # 2. CREATE TEMPORARY "THINKING" BUBBLE
        thinking_bubble = ft.Row([
            ft.ProgressRing(width=16, height=16, stroke_width=2, color=ft.Colors.BLUE_400),
            ft.Text("Thinking...", italic=True, color=ft.Colors.WHITE_70)
        ])
        chat_history.controls.append(thinking_bubble)

        # 3. Lock input
        user_input.value = ""
        user_input.disabled = True
        send_button.disabled = True
        page.update() 
        await asyncio.sleep(0.1) 
        
        print("4. UI updated to loading state. Calling API...") 

        try:
            # 4. Use the persistent chat session (Memory Enabled)
            response = await ai_chat.send_message(prompt)
            print("5. API response received!")

            print("\n--- RAW RESPONSE DUMP ---")
            print(response)
            print("-------------------------\n")

            # 5. Remove bubble and show response

            if thinking_bubble in chat_history.controls:
                chat_history.controls.remove(thinking_bubble)

            # Display the main AI response
            chat_history.controls.append(
                ft.Markdown(
                    response.text,
                    selectable=True,
                    extension_set=ft.MarkdownExtensionSet.GITHUB_WEB,
                    code_theme="atom-one-dark",
                )
            )
            
            
                
        except Exception as ex:
            print(f"ERROR: {ex}") 
            if thinking_bubble in chat_history.controls:
                chat_history.controls.remove(thinking_bubble)
            chat_history.controls.append(ft.Text(f"Error: {ex}", color=ft.Colors.RED))

        


        # 6. RESET UI
        user_input.disabled = False
        send_button.disabled = False
        page.update() 
        await user_input.focus()
        
        
        print("6. UI reset complete.")

    # --- 4. UI COMPONENTS ---
    chat_history = ft.Column(scroll=ft.ScrollMode.ADAPTIVE, expand=True, auto_scroll=True)

    user_input = ft.TextField(
        hint_text="Ask about a cyber incident...",
        expand=True,
        on_submit=send_click, 
        autofocus=True, 
    )
    
    send_button = ft.IconButton(icon=ft.Icons.SEND, on_click=send_click)

    chat_view = ft.Column([
        ft.Container(content=chat_history, expand=True),
        ft.Row([user_input, send_button])
    ], expand=True, visible=True)
    
    guide_view = ft.Column([
        ft.Text("Guide", size=24, weight=ft.FontWeight.BOLD),
        ft.ExpansionTile(
            title=ft.Text("Usage Guide", weight=ft.FontWeight.BOLD),
            controls=[
                ft.Container(
                    content=ft.Markdown(
                        textwrap.dedent("""
                        The AI in this application is designed to handle conversations in a structured manner. It is important to follow the advice set out in this guide to avoid unexpected issues.

                        ### 1. Initial Input
                        When initiating the conversation, **begin with either asking for a crime script of a specific cyber crime type** *(e.g., 'Give me a crime script for spear phishing')*, or a scenario of a live problem *(e.g., 'I think I have been hacked and my files have been encrypted...')*. While this level of brevity is permitted, the more detailed your initial prompt, the more likely you will receive an accurate and relevant crime script. 

                        ### 2. Script Refinement
                        The AI will respond with a crime script based on your prompt and will ask for your feedback on it. If you are *not* happy with it, recommend adjustments to the script, and the AI will make relevant changes. Continue this loop until you are satisfied with the script.

                        ### 3. Stage Selection
                        The AI will then ask you which stage of the script you would like to look into further or which step most accurately describes the current live scenario. **You will respond with a specific number or stage name.**

                        ### 4. Intervention Mapping
                        The AI will respond with a list of possible intervention points for that step, which are ways to prevent or mitigate the crime from that stage, including the estimated cost, effectiveness, and risk. The AI will then ask which intervention point you would like to take action on. **You will respond with a specific number or intervention point name.**

                        ### 5. Guided Execution
                        The AI will provide advice on how to implement this mitigation or prevention. From this point, the conversation is more fluid, as you can converse with it to implement the fix based on the specific requirements of your system. 

                        **Recommendation:** At this stage, it is advised you use AI software that is specifically built for handling software implementations, though you can continue to communicate with this assistant if you wish.
                    """).strip()
                    ),
                    padding=20,
                )
            ]
        ),

        ft.ExpansionTile(
            title=ft.Text("FAQ", weight=ft.FontWeight.BOLD),
            controls=[
                ft.Container(
                    content=ft.Markdown("FAQ text here"),
                    padding=20,
                )
            ]
        ),

        ft.ExpansionTile(
            title=ft.Text("Disclaimers", weight=ft.FontWeight.BOLD),
            controls=[
                ft.Container(
                    content=ft.Markdown("Disclaimers text here"),
                    padding=20,
                )
            ]
        )
    ], expand=True, visible=False, scroll=ft.ScrollMode.ADAPTIVE)

    settings_view = ft.Column([
        ft.Text("Settings", size=24, weight=ft.FontWeight.BOLD),
        ft.Text("Settings will go here")
    ], expand=True, visible=False)

    views = {
        "Chat": chat_view,
        "Guide": guide_view,
        "Settings": settings_view
    }

    nav_row = ft.Row([
        ft.Button("Chat", on_click=nav_click, data="Chat", bgcolor=ft.Colors.BLUE_900, color=ft.Colors.WHITE),
        ft.Button("Guide", on_click=nav_click, data="Guide", bgcolor=ft.Colors.BLUE_700, color=ft.Colors.WHITE),
        ft.Button("Settings", on_click=nav_click, data="Settings", bgcolor=ft.Colors.BLUE_700, color=ft.Colors.WHITE),
    ])

    def show_main_app(role):
        page.controls.clear()

        page.vertical_alignment = ft.MainAxisAlignment.START
        page.horizontal_alignment = ft.CrossAxisAlignment.START

        if role == "tester":
            settings_view.controls.append(ft.Text("Tester Mode: Limited access", color=ft.Colors.YELLOW_700))
        elif role == "admin":
            settings_view.controls.append(ft.Text("Admin Mode: Full access", color=ft.Colors.GREEN_700))

        page.add(
            ft.Text("Cyber Crime Scripting Framework", size=30, weight=ft.FontWeight.BOLD),
            nav_row,
            ft.Divider(),
            chat_view,
            guide_view,
            settings_view
        )
        page.update()

    def attempt_login(e):
        entered = password_input.value
        if entered == ADMIN_PASS:
            show_main_app("admin")
        elif entered == TESTER_PASS:
            show_main_app("tester")
        else:
            login_error.value = "Incorrect password. Please try again."
            page.update()

    page.vertical_alignment = ft.MainAxisAlignment.CENTER
    page.horizontal_alignment = ft.CrossAxisAlignment.CENTER

    password_input = ft.TextField(
        label="Enter Access Password",
        password=True,
        can_reveal_password=True,
        on_submit=attempt_login,
        width=300,
        autofocus=True
    )
    login_error = ft.Text("", color=ft.Colors.RED)
    login_btn = ft.Button("Login", on_click=attempt_login)



    # --- 5. PAGE LAYOUT ---
    page.add(
        ft.Column([
            ft.Icon(ft.Icons.SECURITY, size=50, color=ft.Colors.BLUE_400),
            ft.Text("Decision Support System", size=24, weight=ft.FontWeight.BOLD),
            ft.Text("If you have been granted access by the developer, you will have been given a password. Enter it below.", size=14, color=ft.Colors.WHITE_54),
            ft.Container(height=15),
            password_input,
            login_error,
            login_btn
        ], alignment=ft.MainAxisAlignment.CENTER, horizontal_alignment=ft.CrossAxisAlignment.CENTER)
    )

# Use ft.run(main) for the latest Flet versions
if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8080))
    ft.run(main, view=ft.AppView.WEB_BROWSER, port=port, assets_dir="assets")


# Message to test the search capability: Search the web for a zero-day vulnerability reported this current week. Create a crime script based on how an attacker would exploit it.