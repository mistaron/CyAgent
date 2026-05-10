import flet as ft
import os
import asyncio # <-- Added to allow a micro-pause for rendering
from google import genai
from dotenv import load_dotenv

load_dotenv()

# --- 1. GEMINI CONFIG ---
API_KEY = os.getenv("GEMINI_API_KEY") 
client = genai.Client(api_key=API_KEY)
MODEL_ID = "gemini-3-flash-preview"

def main(page: ft.Page):
    page.title = "Gemini Cyber Assistant"
    page.theme_mode = ft.ThemeMode.DARK
    page.padding = 20

    # --- 2. LOGIC FUNCTIONS ---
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
        
        # 2. CREATE TEMPORARY "THINKING" BUBBLE IN CHAT
        thinking_bubble = ft.Row([
            ft.ProgressRing(width=16, height=16, stroke_width=2, color=ft.Colors.BLUE_400),
            ft.Text("Thinking...", italic=True, color=ft.Colors.WHITE_70)
        ])
        chat_history.controls.append(thinking_bubble)

        # 3. Lock input (Keep it empty and disabled)
        user_input.value = ""
        user_input.disabled = True
        send_button.disabled = True
        
        # 4. STANDARD UPDATE + ASYNC PAUSE
        page.update() 
        await asyncio.sleep(0.1) 
        
        print("4. UI updated to loading state. Calling API...") 

        try:
            # Asynchronous API call prevents the thread from freezing
            response = await client.aio.models.generate_content(
                model=MODEL_ID,
                contents=prompt,
                config={
                    'system_instruction': (
                        "You are a Cybersecurity Decision Support System based on Crime Scripting. "
                        "You MUST follow this exact conversational flow. Do not skip steps.\n\n"
                        
                        "PHASE 1: SCRIPT GENERATION\n"
                        "When a user presents a problem, generate a plausible 'Crime Script' outlining the attacker's steps (e.g., Reconnaissance, Weaponization, Delivery, Execution). "
                        "Ask the user: 'Does this accurately portray what you think is happening?' Stop and wait for their confirmation.\n\n"
                        
                        "PHASE 2: INTERVENTION MAPPING\n"
                        "If the user confirms the script or provides corrections, identify exactly which stage of the script they are currently in. "
                        "Then, provide 2 to 3 actionable interventions to stop the attack. You MUST format EACH intervention exactly like this:\n"
                        "- **[Action Name]**: [Brief Description]\n"
                        "  - **Cost**: [Time/Money/Processing power required]\n"
                        "  - **Effectiveness**: [High/Medium/Low or Percentage]\n"
                        "  - **Risk of disruption**: [High/Medium/Low]\n"
                        "End by asking the user which intervention they want to execute.\n\n"
                        
                        "PHASE 3: GUIDED EXECUTION\n"
                        "Once the user selects an intervention, provide clear, step-by-step technical instructions to implement it."
                    )
                }
            )
            print("5. API response received!")

            # 5. REMOVE THE TEMPORARY BUBBLE
            chat_history.controls.remove(thinking_bubble)

            # 6. Display Real AI Response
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
            # If it crashes, still remove the bubble so it doesn't spin forever
            if thinking_bubble in chat_history.controls:
                chat_history.controls.remove(thinking_bubble)
            chat_history.controls.append(ft.Text(f"Error: {ex}", color=ft.Colors.RED))

        # 7. RESET UI
        user_input.disabled = False
        send_button.disabled = False

        page.update()
        
        # 8. ASYNC FOCUS + STANDARD UPDATE
        await user_input.focus() 
        
        
        print("6. UI reset complete.")

    # --- 3. UI COMPONENTS ---
    chat_history = ft.Column(scroll=ft.ScrollMode.ADAPTIVE, expand=True, auto_scroll=True)

    user_input = ft.TextField(
        hint_text="Ask about a ransomware scene...",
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
        ft.Text("Documentation and framework guidelines will go here")
    ], expand=True, visible=False)

    settings_view = ft.Column([
        ft.Text("Settings", size=24, weight=ft.FontWeight.BOLD),
        ft.Text("Settings will go here")
    ], expand=True, visible=False)

    views = {
        "Chat": chat_view,
        "Guide": guide_view,
        "Settings": settings_view
    }

    # Reverting to your preferred ft.Button
    nav_row = ft.Row([
        ft.Button("Chat", on_click=nav_click, data="Chat", bgcolor=ft.Colors.BLUE_900, color=ft.Colors.WHITE),
        ft.Button("Guide", on_click=nav_click, data="Guide", bgcolor=ft.Colors.BLUE_700, color=ft.Colors.WHITE),
        ft.Button("Settings", on_click=nav_click, data="Settings", bgcolor=ft.Colors.BLUE_700, color=ft.Colors.WHITE),
    ])

    # --- 4. PAGE LAYOUT ---
    page.add(
        ft.Text("Ransomware Scripting Framework", size=30, weight=ft.FontWeight.BOLD),
        nav_row,
        ft.Divider(),
        chat_view,
        guide_view,
        settings_view
    )

ft.app(target=main, view=ft.AppView.WEB_BROWSER, assets_dir="assets")