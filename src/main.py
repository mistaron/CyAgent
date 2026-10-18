import flet as ft
import requests
import os
import urllib.parse
import base64
import asyncio
import time
import textwrap
import json
from google import genai
from google.genai import types
from dotenv import load_dotenv

load_dotenv()

# --- 1. GEMINI CONFIG ---
API_KEY = os.getenv("GEMINI_API_KEY") 
client = genai.Client(api_key=API_KEY)
MODEL_ID = "gemini-2.5-flash" # Or gemini-2.5-flash for more cost-effective testing during development

PULSEDIVE_TOKEN = os.getenv("PULSEDIVE_API_KEY")

def query_pulsedive_threat(threat_name: str) -> str:
    """
    Searches the PulseDive database for a specific threat, malware family, or campaign.
    CRITICAL INSTRUCTION: You must actively extract and clean the malware name from the user's prompt. 
    Strip away any extra conversational words like 'ransomware', 'malware', 'virus', or 'group' before passing the argument. 
    For example, if the user says 'Ryuk ransomware', you must pass exactly 'Ryuk' into this tool.
    """
    if not PULSEDIVE_TOKEN:
        return "Error: Pulsedive API token is missing."
    url = "https://pulsedive.com/api/info.php"
    # PulseDive takes the query and the key as parameters
    params = {
        "threat": threat_name,
        "key": PULSEDIVE_TOKEN,
        "pretty": "1" # Makes reading the JSON easier for debugging in terminal
    }

    try: 
        response = requests.get(url, params=params)
        if response.status_code == 200:
            # Return the JSON payload directly to Gemini
            return str(response.json())
        else: 
            return f"Error: Received status code {response.status_code} from Pulsedive API."
    except Exception as e:
        return f"Error: An exception occurred while querying Pulsedive API: {str(e)}"
    
def query_virustotal(indicator: str) -> str:
    """
    Searches the VirusTotal v3 API to identify a file (by hash) or a URL.
    Use this tool whenever the user provides a hash or URL to get threat intelligence, tags, and malware names.
    CRITICAL INSTRUCTION: You must pass ONLY the raw alphanumeric hash or the raw URL.
    """
    indicator = indicator.strip()
    api_key = os.environ.get("VIRUSTOTAL_API_KEY")
    
    if not api_key:
        return "Error: VIRUSTOTAL_API_KEY not found in environment variables."

    headers = {
        "accept": "application/json",
        "x-apikey": api_key
    }
    
    # Auto-detect if the indicator is a Hash (MD5=32, SHA1=40, SHA256=64 hex chars)
    is_hash = len(indicator) in (32, 40, 64) and all(c in "0123456789abcdefABCDEF" for c in indicator.lower())
    
    try:
        if is_hash:
            # Route to the Files endpoint
            url = f"https://www.virustotal.com/api/v3/files/{indicator.lower()}"
        else:
            # Route to the URLs endpoint (VT requires base64 url-safe encoding without padding)
            url_id = base64.urlsafe_b64encode(indicator.encode()).decode().strip("=")
            url = f"https://www.virustotal.com/api/v3/urls/{url_id}"

        response = requests.get(url, headers=headers)
        
        if response.status_code == 200:
            data = response.json().get("data", {}).get("attributes", {})
            
            # Extract only the most valuable threat intelligence to save AI context space
            summary = {
                "meaningful_name": data.get("meaningful_name", "Unknown"),
                "names": data.get("names", [])[:5],  # Top 5 known aliases
                "tags": data.get("tags", []),
                "popular_threat_classification": data.get("popular_threat_classification", {}),
                "malicious_votes": data.get("last_analysis_stats", {}).get("malicious", 0)
            }
            return f"VirusTotal Results: {str(summary)}"
            
        elif response.status_code == 404:
            return f"Result: Indicator '{indicator}' not found in the VirusTotal database."
        else: 
            return f"Error: Received status code {response.status_code} from VirusTotal API. {response.text}"
            
    except Exception as e:
        return f"Error: An exception occurred while querying VirusTotal API: {str(e)}"

ADMIN_PASS = os.getenv("ADMIN_PASSWORD")
TESTER_PASS = os.getenv("TESTER_PASSWORD")

if not all([API_KEY, ADMIN_PASS, TESTER_PASS]):
    raise ValueError("Missing required environment variables. Please check your .env file.")

def main(page: ft.Page):
    page.title = "Gemini Cyber Assistant"
    page.theme_mode = ft.ThemeMode.DARK
    page.padding = 20

    # --- 2. SETTINGS CONTROL AND LOGIC ---
    async def save_setting(key, value):
        await ft.SharedPreferences().set(key, value)

    def theme_changed(e):
        page.theme_mode = ft.ThemeMode.DARK if e.control.value else ft.ThemeMode.LIGHT
        page.update()
        page.run_task(save_setting, "dark_mode", e.control.value)

    currency_dropdown = ft.Dropdown(
        label="Currency Indicator",
        options=[ft.dropdown.Option("GBP (£)"), ft.dropdown.Option("USD ($)"), ft.dropdown.Option("EUR (€)")],
        value="GBP (£)"
    )
    currency_dropdown.on_change = lambda e: page.run_task(save_setting, "currency", e.control.value)

    temp_slider = ft.Slider(
        label="Temperature (Creativity): {value}",
        min=0.0, max=2.0, divisions=10, round=1, value=1.0
    )
    temp_slider.on_change = lambda e: page.run_task(save_setting, "temperature", e.control.value)

    verbosity_dropdown = ft.Dropdown(
        label="Response Verbosity",
        options=[ft.dropdown.Option("Concise"), ft.dropdown.Option("Normal"), ft.dropdown.Option("Verbose")],
        value="Normal"
    )
    verbosity_dropdown.on_change = lambda e: page.run_task(save_setting, "verbosity", e.control.value)

    complexity_dropdown = ft.Dropdown(
        label="Technical Complexity",
        options=[ft.dropdown.Option("Standard"), ft.dropdown.Option("Simple")],
        value="Standard"
    )
    complexity_dropdown.on_change = lambda e: page.run_task(save_setting, "complexity", e.control.value)

    theme_switch = ft.Switch(label="Dark Mode", value=True)
    theme_switch.on_change = theme_changed

    async def wipe_storage_click(e):
        await ft.SharedPreferences().clear()
        # Clear the in-memory chat UI as well
        try:
            chat_history.controls.clear()
            page.update()
        except Exception:
            pass
        snack = ft.SnackBar(ft.Text("Storage wiped. Please refresh the page to return to the login screen."))
        page.overlay.append(snack)
        snack.open = True
        page.update()

    # --- 3. CHAT CONTROLS ---
    chat_history = ft.Column(scroll=ft.ScrollMode.ADAPTIVE, expand=True, auto_scroll=True)

    async def export_chat_click(e):
        chat_content = "CyAgent Chat Export\n\n"
        
        # Loop through chat history and extract text
        for ctrl in chat_history.controls:
            try:
                # Check if the control directly has text
                if hasattr(ctrl, 'value') and ctrl.value:
                    chat_content += f"{ctrl.value}\n\n"
                # Check if the control is a container (like a Row or Column) and check its children
                elif hasattr(ctrl, 'controls'):
                    for sub_ctrl in ctrl.controls:
                        if hasattr(sub_ctrl, 'value') and sub_ctrl.value:
                            chat_content += f"{sub_ctrl.value}\n\n"
            except Exception:
                pass
        
       
        await ft.Clipboard().set(chat_content)
        
        # Show a confirmation popup
        snack = ft.SnackBar(
            content=ft.Text("Chat log copied to clipboard! You can now paste it into a text file."),
            bgcolor=ft.Colors.GREEN_700
        )
        page.overlay.append(snack)
        snack.open = True
        page.update()

    # --- Chat persistence helpers ---
    async def save_chat_to_prefs():
        try:
            entries = []
            for ctrl in chat_history.controls:
                try:
                    # Prefer structured markdown when available
                    if hasattr(ctrl, 'text') and ctrl.text:
                        content = ctrl.text
                        typ = 'text'
                    elif hasattr(ctrl, 'value') and ctrl.value:
                        content = ctrl.value
                        # Heuristic: treat longer entries with markdown-like content as markdown
                        typ = 'markdown' if '\n' in str(content) or ('**' in str(content) or '```' in str(content)) else 'text'
                    elif hasattr(ctrl, 'controls'):
                        # collect textual children
                        sub_texts = []
                        for sub in ctrl.controls:
                            if hasattr(sub, 'value') and sub.value:
                                sub_texts.append(str(sub.value))
                            elif hasattr(sub, 'text') and sub.text:
                                sub_texts.append(str(sub.text))
                        if sub_texts:
                            content = "\n".join(sub_texts)
                            typ = 'text'
                        else:
                            continue
                    else:
                        continue

                    entries.append({'type': typ, 'content': str(content)})
                except Exception:
                    continue

            await ft.SharedPreferences().set("chat_history", json.dumps(entries))
        except Exception as e:
            print(f"Failed to save chat: {e}")

    async def restore_chat_from_prefs():
        try:
            prefs = ft.SharedPreferences()
            if await prefs.contains_key("chat_history"):
                raw = await prefs.get("chat_history")
                if raw:
                    try:
                        entries = json.loads(raw)
                    except Exception:
                        entries = []

                    chat_history.controls.clear()
                    for item in entries:
                        typ = item.get('type', 'text')
                        content = item.get('content', '')
                        if not content:
                            continue
                        if typ == 'markdown':
                            chat_history.controls.append(
                                ft.Markdown(content, selectable=True, extension_set=ft.MarkdownExtensionSet.GITHUB_WEB)
                            )
                        else:
                            chat_history.controls.append(ft.Text(content))
                    page.update()
        except Exception as e:
            print(f"Failed to restore chat: {e}")

    # --- 4. SYSTEM INSTRUCTIONS & CHAT INITIALIZATION ---
    # We define these once so the AI maintains its "State Machine" personality
    sys_instruction = (
    "You are a Cybersecurity Decision Support System based on Crime Scripting. "
    "You MUST follow this exact conversational flow based on the user's input type. Do not skip steps.\n\n"
    
    "PHASE 1: INPUT CLASSIFICATION & SCRIPT GENERATION\n"
    "The user will provide one of two valid input types:\n"
    "1. A LIVE PROBLEM (e.g., 'I think I am under attack...').\n"
    "2. A PRE-DEFINED CRIME TYPE / HYPOTHETICAL (e.g., 'Create a crime script for a homograph attack...').\n\n"
    
    "CRITICAL TOOL RULE (EXPLICIT INVOCATION): If the user explicitly asks you to use a specific database or API "
    "(e.g., 'Using PulseDive...', 'Check this on VirusTotal...'), you MUST execute the relevant tool "
    "(`query_pulsedive_threat` or `query_virustotal`) BEFORE generating your response. "
    
    "If the tool returns a 'not found' error, you MUST politely refuse to generate the crime script. Explain that "
    "without successfully identifying the file or URL via the API, you lack the necessary context to build an accurate script, "
    "and ask if they have another hash or URL to test. "
    
    "If the tool confirms it is malicious, look closely at the returned data (such as 'tags', 'names', or 'popular_threat_classification') "
    "to identify the specific malware family. Once the API reveals the malware family name, you are PERMITTED to use your own "
    "internal training data to cross-reference that malware and build a highly specific and accurate crime script.\n\n"
    
    "Action: Generate a plausible 'Crime Script' outlining the attacker's steps (e.g., Reconnaissance, Weaponization, Delivery, Execution, Post-Condition).\n"
    "- For a LIVE PROBLEM, conclude by asking: 'Does this accurately portray what you think is happening?'\n"
    "- For a PRE-DEFINED CRIME TYPE, conclude by asking: 'Does this accurately capture the mechanics of this attack vector?'\n"
    "Stop and wait for the user's confirmation or adjustments.\n\n"
    
    "PHASE 2: STAGE SELECTION & INTERVENTION MAPPING\n"
    "Once the user is satisfied with the script structure, pivot your next question based on the input type:\n"
    "- For a LIVE PROBLEM, ask: 'Which stage of this script do you believe you are currently in?'\n"
    "- For a PRE-DEFINED CRIME TYPE, ask: 'Which stage of this script would you like to explore or look at?'\n\n"
    "- If there are no plausible intervention points for the selected stage, you MUST inform the user that no interventions are available and ask if they would like to select a different stage.\n"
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
    
    # Helper function to bundle settings into the chat API configuration
    def create_ai_chat(selected_tools=None):
        if selected_tools is None:
            selected_tools = [query_pulsedive_threat, query_virustotal]
        
        # Grab current UI values
        current_currency = currency_dropdown.value
        current_verbosity = verbosity_dropdown.value
        current_temp = float(temp_slider.value)
            
        # Dynamically append instructions based on settings
        dynamic_sys_instruction = sys_instruction + (
            f"\n\nUSER SETTINGS OVERRIDE: You must present all financial costs in {current_currency}. "
            f"You must make your responses {current_verbosity} in length."
        )

        if complexity_dropdown.value == "Simple":
            dynamic_sys_instruction += (
                " Use simple, accessible language for a computer-proficient user who may not be cyber-proficient. "
                "Avoid unnecessary technical detail, explain uncommon acronyms the first time they appear, "
                "and briefly define cybersecurity terms when they are needed."
            )

        # Initialize the persistent chat session with memory and apply instructions
        return client.aio.chats.create(
            model=MODEL_ID,
            config={
                'system_instruction': dynamic_sys_instruction,
                'temperature': current_temp,
                'tools': selected_tools
            }
        )
    
    # Initialize the first chat instance
    ai_chat = create_ai_chat()

    # --- 5. LOGIC FUNCTIONS ---
    def nav_click(e):
        selected_page = e.control.data
        for btn in nav_row.controls:
            if btn.data == selected_page:
                btn.bgcolor = ft.Colors.BLUE_800
            else:
                btn.bgcolor = ft.Colors.BLUE_700

        for name, view_item in views.items():
            view_item.visible = (name == selected_page)
        page.update()

    current_tool_mode = "API"  # Default mode

    async def apply_settings_click(e):
        nonlocal ai_chat, current_tool_mode
        
        # Determine which tools are currently active
        if current_tool_mode == "google":
            selected_tools = [types.Tool(google_search=types.GoogleSearch())]
        else:
            selected_tools = [query_pulsedive_threat, query_virustotal]
            
        # Re-initialize the chat session using the helper function
        ai_chat = create_ai_chat(selected_tools=selected_tools)
        
        # Clear the chat history and add a notification bubble
        chat_history.controls.clear()
        chat_history.controls.append(
            ft.Text("Settings applied. Chat context has been cleared.", color=ft.Colors.GREEN_400)
        )
        
        # Show a green confirmation popup
        snack = ft.SnackBar(
            content=ft.Text("Settings applied successfully!"), 
            bgcolor=ft.Colors.GREEN_700
        )
        page.overlay.append(snack)
        snack.open = True
        
        page.update()

    async def send_click(e):

        nonlocal current_tool_mode, ai_chat # Allows to modify outer variables
        print("1. Send triggered") 
        prompt = user_input.value
        if not prompt:
            print("2. Input empty, returning") 
            return

        print(f"3. Processing prompt: {prompt}") 

        desired_tool = "google" if search_toggle.value else "API" # Determine desired tool based on toggle state

        # If user changed the tool mode, chat session MUST be reset to avoid tool conflicts
        if desired_tool != current_tool_mode:
            current_tool_mode = desired_tool

            # Re-initialise the chat session with the new tool configuration
            if current_tool_mode == "google":
                selected_tools = [types.Tool(google_search=types.GoogleSearch())]
                chat_history.controls.append(ft.Text("Tool switched to Google Search. Previous chat context cleared.", color=ft.Colors.YELLOW_700)
                )
            else:
                selected_tools = [query_pulsedive_threat, query_virustotal]
                chat_history.controls.append(ft.Text("Tool switched to external APIs. Previous chat context cleared.", color=ft.Colors.YELLOW_700)
                )

            # Re-create chat using the helper function so settings are preserved!
            ai_chat = create_ai_chat(selected_tools=selected_tools)


        # 1. Show user message
        chat_history.controls.append(
            ft.Text(f"You: {prompt}", weight=ft.FontWeight.BOLD, color=ft.Colors.BLUE_200)
        )
        # Persist the updated chat after adding the user's message
        page.run_task(save_chat_to_prefs)
        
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
            # Persist the updated chat after adding the AI response
            page.run_task(save_chat_to_prefs)
            
            
                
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

    # --- 6. UI COMPONENTS ---
    chat_history = ft.Column(scroll=ft.ScrollMode.ADAPTIVE, expand=True, auto_scroll=True)

    user_input = ft.TextField(
        hint_text="Ask about a cyber incident...",
        expand=True,
        on_submit=send_click, 
        autofocus=True, 
    )
    
    send_button = ft.IconButton(icon=ft.Icons.SEND, on_click=send_click)

    search_toggle = ft.Switch(
        label="Enable Web Search (Disables non-Gemini APIs)",
        value=False,
        active_color=ft.Colors.BLUE_400
    )

    # Confirmation dialog for deleting chat
    async def perform_delete_chat():
        try:
            await ft.SharedPreferences().set("chat_history", json.dumps([]))
            chat_history.controls.clear()
            page.update()
            snack = ft.SnackBar(content=ft.Text("Chat deleted. You can start fresh now."), bgcolor=ft.Colors.GREEN_700)
            page.overlay.append(snack)
            snack.open = True
        except Exception as ex:
            print(f"Failed to delete chat: {ex}")

    def on_confirm_delete(e):
        delete_confirm_dlg.open = False
        page.update()
        page.run_task(perform_delete_chat)

    def on_cancel_delete(e):
        delete_confirm_dlg.open = False
        page.update()

    delete_confirm_dlg = ft.AlertDialog(
        modal=True,
        title=ft.Text("Delete Chat", weight=ft.FontWeight.BOLD),
        content=ft.Text("Are you sure you want to delete the current chat? This cannot be undone."),
        actions=[
            ft.Button("Cancel", on_click=on_cancel_delete),
            ft.Button("Delete", on_click=on_confirm_delete, color=ft.Colors.WHITE, bgcolor=ft.Colors.RED)
        ],
        actions_alignment=ft.MainAxisAlignment.END
    )

    delete_chat_btn = ft.Button("Delete Chat", icon=ft.Icons.DELETE_FOREVER, color=ft.Colors.WHITE, bgcolor=ft.Colors.RED, on_click=lambda e: open_delete_confirm(e))

    def open_delete_confirm(e):
        if delete_confirm_dlg not in page.overlay:
            page.overlay.append(delete_confirm_dlg)
        delete_confirm_dlg.open = True
        page.update()

    # Place the search toggle on the left and the delete button on the opposite end
    toggle_row = ft.Row([search_toggle, delete_chat_btn], alignment=ft.MainAxisAlignment.SPACE_BETWEEN)

    chat_view = ft.Column([
        toggle_row,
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
                        When initiating the conversation, **begin with either asking for a crime script of a specific cyber crime type** *(e.g., 'Give me a crime script for spear phishing')*, or a scenario of a live problem *(e.g., 'I think I have been hacked and my files have been encrypted...')*. While this level of brevity is permitted, the more detailed your initial prompt, the more likely you will receive an accurate and relevant crime script. If you wish to invoke PulseDive or VirusTotal, you must explicitly request it in your prompt. VirusTotal can parse valid hashes or URLs, while PulseDive can parse malware family names, threat actor groups, and campaigns. If you do not explicitly request a tool, the AI will not use it.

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
                    content=ft.Markdown(
                        textwrap.dedent("""
                        **Q. What is Crime Scripting?**

                        A. Crime Scripting is a method in criminology to define crimes as pre-defined step-by-step procedures, rather than isolated single events, as well as being based on Rational Choice Theory. The term 'Crime Scripting' was coined by Derek B. Cornish.

                        **Q. What is Rational Choice Theory?**

                        A. Rational Choice Theory is a theory created by Ronald R. Clarke and Derek B. Cornish. It proposes that typically, crimes are committed using a rational process of thinking. A criminal will rationally assess the risk and reward of committing a crime, to determine whether they should commit it or not, therefore in most cases, the circumstances of committing the crime are based on immediate environmental factors rather than just the offender's stable disposition. An example of this in effect:

                        *Bob is eating at an empty restaurant. He has finished eating and notices that the staff are in the kitchen, there are no other customers, and no cameras. He therefore rationalises that he can leave without paying, as he is very unlikely to be caught (risk), and will save money (reward).*

                        **Q. How much does the Gemini API cost to use search grounding?**

                        A. For each prompt that requires a Google search from Gemini, it costs 1p/2p. I have ~£10 of credits, and will not be spending any more. So if you are a tester, use search grounding wisely.

                        **Q. Why do I have to choose between Google Searching and cybersecurity API usage? Why not both?**

                        A. Currently, Gemini's search tool cannot be used together with any other APIs.

                        **Q. I have accidentally lost my testing password. What should I do?**

                        A. Please email me at batesjst@outlook.com, and I will send you the password again. Please also use this email to send bug reports.

                        **Q. Has crime scripting seen practical use?**

                        A. Yes. It has seen practical use both generally, and in the cyber space. Examples of users include the Australian Institute of Criminology investigating cyber-fraud, the US National Institute of Justice (NIJ) to investigate stolen data, and an official guide for crime scripting to prevent wilderness problems (e.g. poaching) to be used by national governments, researchers, and law enforcement. However, the method is not ubiquitous yet.

                        **Q. Could I not just go onto Gemini's website and ask it to create a crime script instead?**

                        A. While you could do this, it will not be as accurate nor as reliable as CyAgent. We have carefully tailored the instructions for Gemini so that the responses are structured as a crime script, and consistent. Furthermore, the access to cybersecurity APIs and documents allows Gemini to access more obscure and detailed information on a specific cyber crime that it may not normally have access to (e.g. a very recent type of malware or vulnerability).

                        **Q. What is the core purpose of CyAgent?**

                        A. On its own, CyAgent is best used retroactively as a way to create a crime script based on a crime that has already happened, in order to identify the intervention points of said crime. Therefore if that crime is to happen again, someone like a SOC analyst could identify the stage of the crime, and then the blue team could implement a defense based on one of the suggested intervention points. 

                        CyAgent can also be used in a theoretical sense to predict crime scripts of events that have not yet happened, but this is less reliable due to the unpredictability of a future crime. Ideally, CyAgent would be built into a overall cybersecurity system to be the retroactive protection, or to act on its own in an investigative role.
                        """).strip()
                    ),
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
        ft.Divider(),
        
        ft.Text("Appearance", weight=ft.FontWeight.BOLD),
        theme_switch,
        ft.Container(height=10),
        
        ft.Text("AI Parameters", weight=ft.FontWeight.BOLD),
        currency_dropdown,
        verbosity_dropdown,
        complexity_dropdown,
        ft.Text("Temperature (Lower = more rigid/factual, Higher = more creative/random)", size=12, color=ft.Colors.GREY_400),
        temp_slider,
        ft.Container(height=5),
        ft.Button("Apply Settings & Restart Chat", icon=ft.Icons.RESTART_ALT, on_click=apply_settings_click),
        ft.Container(height=10),
        ft.Text("Data Management", weight=ft.FontWeight.BOLD),
        ft.Row([
            ft.Button("Export Chat Log", icon=ft.Icons.DOWNLOAD, on_click=export_chat_click),
            ft.Button("Wipe Local Storage", icon=ft.Icons.DELETE_FOREVER, color=ft.Colors.RED, on_click=wipe_storage_click)
        ])
    ], expand=True, visible=False, scroll=ft.ScrollMode.ADAPTIVE)

    views = {
        "Chat": chat_view,
        "Guide": guide_view,
        "Settings": settings_view
    }

    nav_row = ft.Row([
        ft.Button("Chat", on_click=nav_click, data="Chat", bgcolor=ft.Colors.BLUE_800, color=ft.Colors.WHITE, expand=1, style=ft.ButtonStyle(shape=ft.RoundedRectangleBorder(radius=0))),
        ft.Button("Guide", on_click=nav_click, data="Guide", bgcolor=ft.Colors.BLUE_700, color=ft.Colors.WHITE, expand=1, style=ft.ButtonStyle(shape=ft.RoundedRectangleBorder(radius=0))),
        ft.Button("Settings", on_click=nav_click, data="Settings", bgcolor=ft.Colors.BLUE_700, color=ft.Colors.WHITE, expand=1, style=ft.ButtonStyle(shape=ft.RoundedRectangleBorder(radius=0))),
    ], width=float("inf"), spacing=0, height=48)

    async def show_main_app(role):
        page.controls.clear()

        page.vertical_alignment = ft.MainAxisAlignment.START
        page.horizontal_alignment = ft.CrossAxisAlignment.START

        if role == "tester":
            settings_view.controls.append(ft.Text("Tester Mode: Limited access", color=ft.Colors.YELLOW_700))
        elif role == "admin":
            settings_view.controls.append(ft.Text("Admin Mode: Full access", color=ft.Colors.GREEN_700))

        # Header: title left, logo right (visible on all views)
        header_row = ft.Row([
            ft.Text("CyAgent - A Cyber Crime Scripting Tool", size=30, weight=ft.FontWeight.BOLD),
            ft.Image(src="src/assets/cyagent_noborder.png", width=80, height=80)
        ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN, vertical_alignment=ft.CrossAxisAlignment.CENTER, height=80)

        page.add(
            header_row,
            nav_row,
            ft.Divider(),
            chat_view,
            guide_view,
            settings_view
        )

        async def agree_click(e):
            # Save local storage flag to remember the user's agreement (same functionality as a cookie)
            await ft.SharedPreferences().set("accepted_terms", True)
            disclaimer_dlg.open = False
            page.update()
        
        disclaimer_dlg = ft.AlertDialog(
            modal=True, # Prevents clicking outside to close
            title=ft.Text("Testing Agreement", weight=ft.FontWeight.BOLD),
            content=ft.Column([
                ft.Text("Please acknowledge the following before testing:"),
                ft.Text("1. This is a testing environment. Do not use real credentials or sensitive data."),
                ft.Text("2. This tool is an active development build, not a production-ready application."),
                ft.Text("3. Token costs are currently paid out-of-pocket by the developer. Please be mindful of your usage."),
                ft.Text("4. By clicking 'Agree', you acknowledge that this is an advisory tool. The developer is not liable for poor advice, misinformation, or hallucinations generated by the Gemini API."),
                ft.Text("5. You can only have 1 chat at a time, and it is saved in browser storage.")
            ], tight=True), # Tight prevents column from taking up whole screen
            actions=[
                ft.Button("I Agree", on_click=agree_click, color=ft.Colors.WHITE, bgcolor=ft.Colors.GREEN_700)
            ],
            actions_alignment=ft.MainAxisAlignment.END,
        )

        if not await ft.SharedPreferences().contains_key("accepted_terms"):
            page.overlay.append(disclaimer_dlg)
            disclaimer_dlg.open = True

        page.update()


        

    async def attempt_login(e):
        entered = password_input.value
        if entered == ADMIN_PASS:
            # Save a flag to remember this device as an admin
            await ft.SharedPreferences().set("is_admin", True)
            await show_main_app("admin")
        elif entered == TESTER_PASS:
            # Calculate expiry time: current time + 7 days (in seconds)
            expiry_timestamp = time.time() + (7 * 24 * 60 * 60)
            await ft.SharedPreferences().set("is_tester", True)
            await ft.SharedPreferences().set("tester_expiry", expiry_timestamp)
            await show_main_app("tester")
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


    # --- 8. PAGE LAYOUT ---
    async def load_initial_screen():
        nonlocal ai_chat
        prefs = ft.SharedPreferences()

        # Load custom settings
        if await prefs.contains_key("dark_mode"):
            is_dark = await prefs.get("dark_mode")
            theme_switch.value = is_dark
            page.theme_mode = ft.ThemeMode.DARK if is_dark else ft.ThemeMode.LIGHT

        if await prefs.contains_key("currency"):
            currency_dropdown.value = await prefs.get("currency")

        if await prefs.contains_key("temperature"):
            temp_slider.value = float(await prefs.get("temperature"))

        if await prefs.contains_key("verbosity"):
            verbosity_dropdown.value = await prefs.get("verbosity")

        if await prefs.contains_key("complexity"):
            complexity_dropdown.value = await prefs.get("complexity")

        page.update()

        # Re-initialize ai_chat with the settings just loaded from local storage
        ai_chat = create_ai_chat()

        # Restore any persisted chat history
        await restore_chat_from_prefs()

        # Check storage asynchronously before rendering the first screen
        has_admin = await ft.SharedPreferences().contains_key("is_admin")
        is_admin = await ft.SharedPreferences().get("is_admin") if has_admin else False

        if is_admin:
            # Bypass login and launch the main app directly
            await show_main_app("admin")
        else:
            # User is not recognized; show the login screen
            page.add(
                ft.Column([
                    ft.Icon(ft.Icons.SECURITY, size=50, color=ft.Colors.BLUE_400),
                    ft.Text("CyAgent", size=24, weight=ft.FontWeight.BOLD),
                    ft.Text("If you have been granted access by the developer, you will have been given a password. Enter it below.", size=14, color=ft.Colors.WHITE_54),
                    ft.Container(height=15),
                    password_input,
                    login_error,
                    login_btn
                ], alignment=ft.MainAxisAlignment.CENTER, horizontal_alignment=ft.CrossAxisAlignment.CENTER)
            )
            page.update()

    # Execute the async check within the synchronous main function
    page.run_task(load_initial_screen)

# Use ft.run(main) for the latest Flet versions
if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8080))
    ft.run(main, view=ft.AppView.WEB_BROWSER, port=port, assets_dir="assets")


# Message to test the search capability: Search the web for a zero-day vulnerability reported this current week. Create a crime script based on how an attacker would exploit it.
# Message to test VT: Using VirusTotal, create a crime script based on the execution of a file with this hash: 24d004a104d4d54034dbcffc2a4b19a11f39008a575aa614ea04703480b1022c
# Message to test normal features: Create a crime script based on how an attacker might exploit a zero-day vulnerability from 2021 (you can choose the specific vulnerability CVE)
# cb336a6e3fc0e9aa62b5768bffc207c09b372546636a5c58057a1b6d0708df06 (new malware)


# Message test for presentation (Emotet malware):  Using VirusTotal, create a crime script based on the execution of a file with this hash: 859a41b911688b00e104e9c474fc7aaf7b1f2d6e885e8d7fbf11347bc2e21eaa