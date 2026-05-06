import flet as ft
import os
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

    # --- 2. UI COMPONENTS ---
    # This is where the AI's answer will appear
    chat_history = ft.Column(scroll=ft.ScrollMode.ADAPTIVE, expand=True)

    # The "Search Bar" (Input field)
    user_input = ft.TextField(
        hint_text="Ask about a ransomware scene...",
        expand=True,
        on_submit=lambda e: send_click(e), # Allows pressing 'Enter' to send
    )

    # --- 3. THE LOGIC ---
    def send_click(e):
        if not user_input.value:
            return

        # 1. Show user's message in the UI
        chat_history.controls.append(
            ft.Text(f"You: {user_input.value}", weight=ft.FontWeight.BOLD, color=ft.Colors.BLUE_200)
        )
        
        # 2. Clear input and show a loading indicator
        prompt = user_input.value
        user_input.value = ""
        page.update()

        try:
            # 3. Call Gemini
            response = client.models.generate_content(
                model=MODEL_ID,
                contents=prompt,
                config={'system_instruction': "You are a cybersecurity expert. Use Markdown for formatting."}
            )

            # 4. Use ft.Markdown for proper text formatting
            chat_history.controls.append(
                ft.Markdown(
                    response.text,
                    selectable=True,
                    extension_set=ft.MarkdownExtensionSet.GITHUB_WEB,
                    code_theme="atom-one-dark",
                )
            )
        except Exception as ex:
            chat_history.controls.append(ft.Text(f"Error: {ex}", color=ft.Colors.RED))

        page.update()

    # --- 4. PAGE LAYOUT ---
    page.add(
        ft.Text("Ransomware Scripting Framework", size=30, weight=ft.FontWeight.BOLD),
        ft.Divider(),
        ft.Container(content=chat_history, expand=True), # The chat area
        ft.Row([user_input, ft.IconButton(icon=ft.Icons.SEND, on_click=send_click)]) # The input bar
    )

ft.app(target=main)
