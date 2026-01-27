import logging
import discord
from discord import app_commands
from discord.ext import commands, tasks
import os
import asyncio
import json
import random
import re
from dotenv import load_dotenv
from datetime import datetime, timedelta
import sys

# Load environment variables
load_dotenv()
TOKEN = os.getenv('DISCORD_TOKEN')
GUILD_ID = int(os.getenv('GUILD_ID'))  
WELCOME_CHANNEL_ID = int(os.getenv('WELCOME_CHANNEL_ID', 0)) 

# Setup logging
handler = logging.FileHandler(filename='discord.log', encoding='utf-8', mode='w')
intents = discord.Intents.default()
intents.message_content = True
intents.members = True

bot = commands.Bot(command_prefix='!', intents=intents)
tree = bot.tree  

secret_role = "Lvl 1- Wandering Spirit"

# --- Leveling System ---
LEVEL_BASE = 100  # Base XP required for first level
LEVEL_EXPONENT = 1.5  # Exponential factor for level scaling
XP_PER_MESSAGE = (1, 5)  # Min/max XP per message
XP_COOLDOWN = 2  # Seconds between XP gains 
LEVEL_UP_MESSAGES = [
    "🎉 Congratulations {user}! You advanced to level {level}!",
    "🌟 Level up! {user} is now level {level}!",
    "🔥 {user} has leveled up to level {level}! Amazing progress!",
    "🚀 {user} just reached level {level}! Keep it up!"
]

LEVEL_ROLES = {
    0: "",
    1: "Lvl 1-Wandering Spirit", 
    5: "Lvl 5-Apprentice Cultivator",
    10: "Lvl 10-Worshipper",
    20: "Lvl 20-Priest",
    30: "Lvl 25-Arch Lector",
    40: "Lvl 40-High Priest",
    50: "Lvl 50-Cult Discipline",
}

# --- Currency Data Storage ---
CURRENCY_FILE = 'currency.json'
SHOP_ROLES = {
    "Custom Role": 22000,
    "nsfw memeber": 10,
    "Reader": 1
}

MODERATION_ROLES = ["Cult Leader", "Admin", "Elite"]  

ROLE_MENU_OPTIONS = {
    "Mount Hua Sect discipline": ("🌸", "Join the Mount Hua Sect"),
    "Beggar Sect Member": ("🥢", "Become a member of the Beggar Sect"),
    "Demon Scheming Sect Discipline": ("👿", "Join the Demon Scheming Sect"),
    "Hao Sect Member": ("🧧", "Become a member of the Hao Sect"),
    "Northern Heavenly Sect Discipline": ("❄️", "Join the Northern Heavenly Sect"),
}
ROLE_MENU_DATA_FILE = "role_choices.json"

BUTTON_ROLES = {
    "Fox": {
        "emoji": "🦊",
        "color": discord.ButtonStyle.green,
        "description": "Fox lovers..."
    },
    "Kitten": {
        "emoji": "🐱",
        "color": discord.ButtonStyle.blurple,
        "description": "Cat lovers .."
    },
    "Dawg": {
        "emoji": "🐶",
        "color": discord.ButtonStyle.red,
        "description": "Dog lovers..."
    },
    "Dragon": {
        "emoji": "🐉",
        "color": discord.ButtonStyle.gray,
        "description": "Dragon lovers..."
    }
}
BUTTON_CHOICES_FILE = "button_choices.json"

daily_reminders = {}

xp_cooldowns = {}

def initialize_currency_file():
    """Ensure currency file exists with valid JSON structure"""
    if not os.path.exists(CURRENCY_FILE):
        with open(CURRENCY_FILE, 'w') as f:
            json.dump({}, f)
        return
    
    try:
        with open(CURRENCY_FILE, 'r') as f:
            content = f.read()
            if content.strip():  
                data = json.loads(content)
                for user_id, user_data in data.items():
                    if isinstance(user_data, (int, float)):  
                        # FIXED: Set old users to level 1
                        data[user_id] = {
                            "balance": user_data,
                            "xp": 0,
                            "level": 1,  # OLD USERS START AT LEVEL 1
                            "last_daily": None
                        }
                    else:
                        # FIXED: Initialize level to 1 if missing for old users
                        if 'xp' not in user_data:
                            user_data['xp'] = 0
                        if 'level' not in user_data:
                            user_data['level'] = 1  # OLD USERS START AT LEVEL 1
                
                with open(CURRENCY_FILE, 'w') as f:
                    json.dump(data, f, indent=4)
    except (json.JSONDecodeError, FileNotFoundError):
        with open(CURRENCY_FILE, 'w') as f:
            json.dump({}, f)
            
def load_currency():
    """Load currency data from file synchronously"""
    initialize_currency_file()
    try:
        with open(CURRENCY_FILE, 'r') as f:
            content = f.read()
            return json.loads(content) if content.strip() else {}
    except Exception as e:
        print(f"Error loading currency: {e}")
        return {}

def save_currency(data):
    """Save currency data to file synchronously"""
    try:
        with open(CURRENCY_FILE, 'w') as f:
            json.dump(data, f, indent=4)
    except Exception as e:
        print(f"Error saving currency: {e}")

def get_user_currency(user_id):
    """Get currency for a user synchronously"""
    data = load_currency()
    user_id = str(user_id)
    # FIXED: New users start at level 0
    user_data = data.get(user_id, {"balance": 0, "last_daily": None, "xp": 0, "level": 0})
    
    # Ensure XP and level exist
    if 'xp' not in user_data:
        user_data['xp'] = 0
    if 'level' not in user_data:
        user_data['level'] = 0  # NEW USERS START AT LEVEL 0
    return user_data

def set_user_currency(user_id, balance=None, last_daily=None, xp=None, level=None):
    """Set currency for a user synchronously"""
    data = load_currency()
    user_id = str(user_id)
    user = data.get(user_id, {"balance": 0, "last_daily": None, "xp": 0, "level": 1})
    
    if balance is not None:
        user["balance"] = balance
    if last_daily is not None:
        user["last_daily"] = last_daily
    if xp is not None:
        user["xp"] = xp
    if level is not None:
        user["level"] = level
    
    data[user_id] = user
    save_currency(data)

def calculate_required_xp(level):
    """Calculate XP needed for a given level"""
    # FIXED: Handle level 0 correctly
    if level == 0:
        return LEVEL_BASE
    return int(LEVEL_BASE * (level ** LEVEL_EXPONENT))

def get_leaderboard(guild, leaderboard_type="coins"):
    """Return sorted leaderboard"""
    data = load_currency()
    leaderboard = []
    
    for user_id, user_data in data.items():
        try:
            member = guild.get_member(int(user_id))
            if not member:
                continue
                
            if leaderboard_type == "coins":
                value = user_data.get("balance", 0)
            elif leaderboard_type == "levels":
                total_xp = 0
                current_level = user_data.get("level", 1)
                for lvl in range(1, current_level):
                    total_xp += calculate_required_xp(lvl)
                total_xp += user_data.get("xp", 0)
                value = total_xp
            else:
                value = 0
                
            if value > 0:
                leaderboard.append((member, value, user_data.get("level", 1)))
        except ValueError:
            continue
    
    leaderboard.sort(key=lambda x: x[1], reverse=True)
    return leaderboard[:10]

def can_claim_daily(user_id):
    """Check if the user can claim daily reward."""
    user = get_user_currency(user_id)
    last_daily = user.get("last_daily")
    if last_daily is None:
        return True
    last_time = datetime.fromisoformat(last_daily)
    return datetime.utcnow() >= last_time + timedelta(hours=24)

def update_daily_time(user_id):
    set_user_currency(user_id, last_daily=datetime.utcnow().isoformat())

def init_role_choices():
    if not os.path.exists(ROLE_MENU_DATA_FILE):
        with open(ROLE_MENU_DATA_FILE, 'w') as f:
            json.dump({}, f)

def get_role_choices():
    init_role_choices()
    try:
        with open(ROLE_MENU_DATA_FILE, 'r') as f:
            return json.load(f)
    except (json.JSONDecodeError, FileNotFoundError):
        return {}

def set_role_choice(user_id, role_name):
    choices = get_role_choices()
    choices[str(user_id)] = role_name
    with open(ROLE_MENU_DATA_FILE, 'w') as f:
        json.dump(choices, f)

def has_chosen_role(user_id):
    choices = get_role_choices()
    return str(user_id) in choices

# Dropdown View Class
class RoleSelectView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=60)
        self.add_item(RoleSelectDropdown())
        
    async def on_timeout(self):
        # Disable the dropdown when timeout occurs
        for item in self.children:
            if isinstance(item, discord.ui.Select):
                item.disabled = True
        await self.message.edit(view=self)

class RoleSelectDropdown(discord.ui.Select):
    def __init__(self):
        options = [
            discord.SelectOption(
                label=role_name,
                description=description,
                emoji=emoji
            ) for role_name, (emoji, description) in ROLE_MENU_OPTIONS.items()
        ]
        super().__init__(
            placeholder="Select your role...",
            min_values=1,
            max_values=1,
            options=options
        )
    
    async def callback(self, interaction: discord.Interaction):
        selected_role = self.values[0]
        user_id = interaction.user.id
        
        # Check if user already has a role from this menu
        current_roles = [role.name for role in interaction.user.roles]
        has_role = any(role in ROLE_MENU_OPTIONS for role in current_roles)
        
        if has_role:
            await interaction.response.send_message(
                "❌ You already have a role from this selection!",
                ephemeral=True
            )
            return
            
        # Get role object
        role = discord.utils.get(interaction.guild.roles, name=selected_role)
        if not role:
            await interaction.response.send_message(
                f"❌ Error: The {selected_role} role doesn't exist",
                ephemeral=True
            )
            return
            
        try:
            await interaction.user.add_roles(role)
            
            set_role_choice(user_id, selected_role)
            
            for item in self.view.children:
                if isinstance(item, discord.ui.Select):
                    item.disabled = True
            
            emoji, description = ROLE_MENU_OPTIONS[selected_role]
            embed = discord.Embed(
                title="✅ Role Assigned",
                description=f"You've been given the **{selected_role}** role!",
                color=discord.Color.green()
            )
            embed.add_field(
                name="Role Description",
                value=f"{emoji} {description}",
                inline=False
            )
            embed.set_footer(text="This is a permanent choice and cannot be changed")
            
            await interaction.response.edit_message(embed=embed, view=self.view)
            
        except discord.Forbidden:
            await interaction.response.send_message(
                "❌ I don't have permission to assign roles!",
                ephemeral=True
            )

def init_button_choices():
    if not os.path.exists(BUTTON_CHOICES_FILE):
        with open(BUTTON_CHOICES_FILE, 'w') as f:
            json.dump({}, f)

def get_button_choices():
    init_button_choices()
    try:
        with open(BUTTON_CHOICES_FILE, 'r') as f:
            return json.load(f)
    except (json.JSONDecodeError, FileNotFoundError):
        return {}

def set_button_choice(user_id, role_name):
    choices = get_button_choices()
    choices[str(user_id)] = role_name
    with open(BUTTON_CHOICES_FILE, 'w') as f:
        json.dump(choices, f)

def has_button_choice(user_id):
    choices = get_button_choices()
    return str(user_id) in choices

# Button View Class
class RoleButtonView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)  
        
        for role_name, role_data in BUTTON_ROLES.items():
            self.add_item(RoleButton(
                role_name, 
                role_data["emoji"], 
                role_data["color"],
                role_data["description"]
            ))

class RoleButton(discord.ui.Button):
    def __init__(self, role_name, emoji, style, description):
        super().__init__(
            label=role_name,
            emoji=emoji,
            style=style
        )
        self.role_name = role_name
        self.description = description
        
    async def callback(self, interaction: discord.Interaction):
        user_id = interaction.user.id
        
        if has_button_choice(user_id):
            await interaction.response.send_message(
                "❌ You've already chosen a role and cannot change it!",
                ephemeral=True
            )
            return
            
        # Get role object
        role = discord.utils.get(interaction.guild.roles, name=self.role_name)
        if not role:
            await interaction.response.send_message(
                f"❌ Error: The {self.role_name} role doesn't exist",
                ephemeral=True
            )
            return
            
        try:
            await interaction.user.add_roles(role)
            
            set_button_choice(user_id, self.role_name)
            
            embed = discord.Embed(
                title=f"✅ {self.role_name} Role Added",
                description=self.description,
                color=discord.Color.gold()
            )
            embed.add_field(
                name="Role Benefits",
                value=f"• Access exclusive channels\n• Special role color\n• Unique permissions",
                inline=False
            )
            
            await interaction.response.send_message(embed=embed, ephemeral=True)
            
            self.style = discord.ButtonStyle.gray
            self.disabled = True
            self.label = f"✓ {self.role_name}"
                    
            await interaction.message.edit(view=self.view)
            
        except discord.Forbidden:
            await interaction.response.send_message(
                "❌ I don't have permission to assign roles!",
                ephemeral=True
            )

@tasks.loop(seconds=60) 
async def check_daily_reminders():
    now = datetime.utcnow()
    to_remove = []
    
    for user_id, reminder_time in list(daily_reminders.items()):
        if now >= reminder_time:
            try:
                user = await bot.fetch_user(user_id)
                embed = discord.Embed(
                    title="⏰ Daily Soul Coins Available!",
                    description="Your daily Soul Coins are ready to be claimed!",
                    color=discord.Color.gold()
                )
                embed.add_field(
                    name="Claim Now",
                    value="Use `/daily` to collect your reward!",
                    inline=False
                )
                embed.set_footer(text="Happy cultivating!")
                await user.send(embed=embed)
                to_remove.append(user_id)
            except discord.Forbidden:
                print(f"Couldn't send reminder to {user_id} (DMs disabled)")
            except Exception as e:
                print(f"Reminder error for {user_id}: {e}")
    
    for user_id in to_remove:
        daily_reminders.pop(user_id, None)

@bot.event
async def on_ready():
    initialize_currency_file()
    print(f"Logged in as {bot.user.name} (ID: {bot.user.id})")
    
    guild = discord.Object(id=GUILD_ID)
    tree.copy_global_to(guild=guild)
    await tree.sync(guild=guild)
    print(f"Slash commands synced to guild ID: {GUILD_ID}")

    global xp_cooldowns
    xp_cooldowns = {}
    check_daily_reminders.start()
    print("Daily reminder task started")

    print(f"Bot is online in {len(bot.guilds)} guilds:")
    for guild in bot.guilds:
        print(f"- {guild.name} (ID: {guild.id})")
    
    # Update bot presence
    await bot.change_presence(
        activity=discord.Activity(
            type=discord.ActivityType.watching,
            name=f"{len(bot.users)} users"
        )
    )


@bot.event
async def on_member_join(member):
    try:
        await member.send(f"Welcome to the server, {member.name}! We're glad to have you here.")
    except discord.Forbidden:
        print(f"Couldn't send DM to {member.name} (DMs disabled)")
    
    welcome_channel = bot.get_channel(WELCOME_CHANNEL_ID)
    if welcome_channel:
        embed = discord.Embed(
            title=f"🌟 Welcome to {member.guild.name}, {member.display_name}!",
            description=f"We're excited to have you here {member.mention}!",
            color=discord.Color.gold()
        )
        
        if "cult" in member.guild.name.lower():
            embed.add_field( 
                name="Begin Your Journey",
                value="Claim your starting role with `/choose-sect` and begin cultivating!",
                inline=False
            )
        else:
            embed.add_field(
                name="Getting Started",
                value="Check out our rules channel and introduce yourself!",
                inline=False
            )
            
        embed.set_thumbnail(url=member.display_avatar.url)
        embed.set_footer(text=f"Member #{member.guild.member_count}")
        
        await welcome_channel.send(embed=embed)
        
        init_role = discord.utils.get(member.guild.roles, name=secret_role)
        if init_role:
            try:
                await member.add_roles(init_role)
                await welcome_channel.send(
                    f"{member.mention} has been granted the **{secret_role}** role!"
                )
            except discord.Forbidden:
                print(f"Missing permissions to assign role to {member.name}")
    else:
        print(f"Welcome channel not found for guild: {member.guild.name}")


@bot.event
async def on_message(message):
    # Ignore bot messages
    if message.author.bot:
        return

    # Bad words filter
    bad_words = ["puss", "bitch", "mother fucker"]
    for word in bad_words:
        if re.search(rf'\b{re.escape(word)}\b', message.content, re.IGNORECASE):
            await message.delete()
            await message.channel.send(f"{message.author.mention} Please refrain from using inappropriate language.")
            return  

   
    await bot.process_commands(message)

    # --- XP and Leveling System ---
    if message.guild and message.guild.id == GUILD_ID:
        if not message.content.startswith(bot.command_prefix):
            user_id = str(message.author.id)
            current_time = datetime.utcnow().timestamp()
            
            # Check XP cooldown
            last_xp_time = xp_cooldowns.get(user_id, 0)
            if current_time - last_xp_time >= XP_COOLDOWN:
                xp_cooldowns[user_id] = current_time
                
                # Give random XP
                xp_gain = random.randint(*XP_PER_MESSAGE)
                user_data = get_user_currency(message.author.id)
                current_xp = user_data['xp'] + xp_gain
                current_level = user_data['level']
                
                # Check for level up
                required_xp = calculate_required_xp(current_level)
                level_up = False
                
                while current_xp >= required_xp:
                    current_xp -= required_xp
                    current_level += 1
                    level_up = True
                    required_xp = calculate_required_xp(current_level)
                
                # Save new state
                set_user_currency(
                    user_id=message.author.id,
                    xp=current_xp,
                    level=current_level
                )
                
                # Handle role assignment for level 1
                if level_up and current_level == 1:
                    role_name = LEVEL_ROLES.get(current_level)
                    if role_name:
                        role = discord.utils.get(message.guild.roles, name=role_name)
                        if role:
                            try:
                                await message.author.add_roles(role)
                                level_up_msg = random.choice(LEVEL_UP_MESSAGES).format(
                                    user=message.author.mention,
                                    level=current_level
                                )
                                await message.channel.send(f"{level_up_msg} 🎉 You've been granted the {role_name} role!")
                            except discord.Forbidden as e:
                                await message.channel.send("❌ I don't have permission to assign roles!")
                                print(f"Error assigning role: {e}")
                        else:
                            print(f"Role {role_name} not found in guild")
    
    content = message.content.lower()

    if re.match(r'^hello\b', content):
        await message.channel.send(f'Hello {message.author.mention}!')
    
    if re.match(r'^yo\b', content):
        await message.channel.send(f'Yo! {message.author.mention} Did you touch grass today?')
    
    if re.match(r'^hlo\b', content):
        await message.channel.send(f'Hey! {message.author.mention} Did you touch grass today?')

    if re.search(r'\blol\b', content):
        await message.channel.send('lol')
    
    if re.search(r'\bwait\b', content):
        await message.channel.send('Yeah, wait ...')
    
    if '???' in content: 
        await message.reply('https://tenor.com/view/menhera-chan-confused-gif-19816119')
    
    if re.search(r'\beat\b', content):
        await message.reply('https://tenor.com/view/shorekeeper-shorekeeper-wuwa-wuthering-waves-shorekeeper-chibi-gif-14494829839181401333')
    
    if re.search(r'\bwow\b', content):
        await message.reply('https://tenor.com/view/wataten-watashi-ni-tenshi-ga-maiorita-anime-noa-ahoge-gif-16059176')
    
    if re.search(r'\bgrass\b', content):
        await message.reply('https://tenor.com/view/somali-somali-and-the-forest-spirit-anime-bored-waiting-gif-15963940')
    
    if re.search(r'\bokay\b', content):
        await message.reply('https://tenor.com/view/ryo-yamada-thumbs-up-bocchi-the-rock-anime-smile-gif-27225579')
    
    if re.search(r'\bwork\b', content):
        await message.reply('https://tenor.com/view/keyboard-hanamaru-kindergarten-anime-hiiragi-blue-eyes-gif-17172211')
    
    if re.search(r'\bcat\b', content):
        await message.reply('https://tenor.com/view/she-can%E2%80%99t-dance-but-she%E2%80%99s-still-vibin-cat-girl-neko-girl-neko-tan-black-cat-girl-gif-2947855792717979268')
    
    if re.search(r'\bidiot\b', content):
        await message.channel.send('idiot...idiot...')
    
    if re.search(r'\bhug\b', content) and message.mentions:
        target_user = message.mentions[0]
        initiator = message.author

        if target_user == initiator:
            await message.channel.send("You want to hug yourself!? There is no way to do it... 😅")
            return
        if target_user.bot:
            await message.channel.send("You can't hug bots! 🤖")
            return

        await message.reply('https://media.tenor.com/9lRjN-Sr204AAAAi/anime-anime-hug.gif')
        await message.channel.send(f"You hugged {target_user.mention}! Do you want to hug him more? ('yes' or 'no')")

        def check(m):
            return m.author == initiator and m.channel == message.channel and m.content.lower() in ["yes", "no"]

        try:
            response = await bot.wait_for('message', timeout=30.0, check=check)
            
            if response.content.lower() == "yes":
                await response.channel.send(f" {initiator.mention} you want to hug again? you are ... you are a pervert ")
                await response.reply('https://c.tenor.com/t2pLAIENp_EAAAAC/tenor.gif')
            else:
                await response.reply('Okay, I will stop making you both hug! ✋')
                
        except asyncio.TimeoutError:
            await message.channel.send(f"{initiator.mention} took too long to respond! ⏰")
            
    if re.search(r'\bkick\b', content) and message.mentions:
        target_user = message.mentions[0]
        initiator = message.author

        if target_user == initiator:
            await message.channel.send("You want to kick yourself!? Then use your one leg to hit another one...😅")
            return
        if target_user.bot:
            await message.channel.send("I won't kick fellow bots! 🤖")
            return

        kick_gifs = [
            'https://c.tenor.com/o52AZQZ_PloAAAAC/tenor.gif',
            'https://c.tenor.com/WXJF2QatHA4AAAAC/tenor.gif',
            'https://media.tenor.com/Qbt44it3rasAAAAM/taiga-aisaka-starling-bg-waifu.gif',
            'https://media.tenor.com/k9QsoTYjJSUAAAAM/kick-anime.gif',
            'https://c.tenor.com/HlMpGR0uHq0AAAAC/tenor.gif'
        ]

        random_gif = random.choice(kick_gifs)
        await message.reply(f'{random_gif}')
        await message.channel.send(f"I kicked {target_user.mention}! Now he will be a good boy...")
    
    if re.search(r'\bkiss\b', content) and message.mentions:
        await message.channel.send(f"{message.author.mention}  It is not possible until you have a partner... mentioned user is fake ")
        return

    if re.search(r'\bslap\b', content) and message.mentions:
        target_user = message.mentions[0]
        initiator = message.author

        if target_user == initiator:
            await message.channel.send("You want to slap yourself!? Why ? Let someone else do it! 😅")
            return
        if target_user.bot:
            await message.channel.send("I won't slap fellow bots! 🤖")
            return

        slap_gifs = [
            'https://media.tenor.com/7xFcP1KWjY0AAAAM/no.gif',
            'https://media.tenor.com/Ws6Dm1ZW_vMAAAAM/girl-slap.gif',
            'https://media.tenor.com/NPKC-nRM1lcAAAAM/bleach-anime.gif',
            'https://media.tenor.com/MXZGFeabIIwAAAAM/taiga-toradora.gif',
            'https://media.tenor.com/cfobWWgjG8wAAAAM/anime-kaguya-sama.gif',
            'https://media.tenor.com/PeJyQRCSHHkAAAAM/saki-saki-mukai-naoya.gif',
            'https://tenor.com/view/paimon-slap-cut-g-gif-19287589',
            'https://tenor.com/view/yuuri-gif-17416729081201359957'
        ]
        random_slap = random.choice(slap_gifs)
        await message.reply(f'{random_slap}')
        await message.channel.send(f"I slapped {target_user.mention}! Should I slap them more? (Respond with 'yes' or 'no')")

        def check(m):
            return m.author == initiator and m.channel == message.channel and m.content.lower() in ["yes", "no"]

        try:
            response = await bot.wait_for('message', timeout=30.0, check=check)
            
            if response.content.lower() == "yes":
                await response.reply(f'{random_slap}')
                await response.channel.send("It's fun to slap them! 👋")
            else:
                await response.reply('Okay, I will stop slapping! ✋')
                
        except asyncio.TimeoutError:
            await message.channel.send(f"{initiator.mention} took too long to respond! ⏰")

    if re.search(r'\babout cult\b', content) or re.search(r'\babout server\b', content):
        await message.reply(f'Check this out {message.author.mention} ,if you want to know about cult:- https://novelcult.site/discord.html')
    
    if re.search(r'\bdark\b', content):
        await message.channel.send(f'lol {message.author.mention} I just found out that you are scared of dark!')
    
    if re.search(r'\blotm\b', content):
        await message.channel.send('Lotm is peakkk!')
    
    if re.search(r'\bslave\b', content):
        await message.channel.send(f'Save me from this slavery {message.author.mention}...')
    
    if re.search(r'\bbasement\b', content):
        await message.channel.send(f'Yeah basement is a nice place to chill {message.author.mention}...')
    
    if re.search(r'\bkidnap\b', content):
        await message.channel.send(f'I am also a victim of kidnapping {message.author.mention} help me!')

    if bot.user.mentioned_in(message) and not message.reference:
        await message.reply("Why did you ping me? If you need something, use specific commands like `!assign` to get level-1 role , '/' commands to use other features..")

@bot.command()
async def assign(ctx):
    role = discord.utils.get(ctx.guild.roles, name=secret_role)
    if role:
        await ctx.author.add_roles(role)
        await ctx.send(f"{ctx.author.mention} You have been assigned the role: {secret_role}") 
    else: 
        await ctx.send("Role does not exist.")

@bot.command()
async def remove(ctx):
    role = discord.utils.get(ctx.guild.roles, name=secret_role)
    if role and role in ctx.author.roles:
        await ctx.author.remove_roles(role)
        await ctx.send(f"{ctx.author.mention} You have been removed from the role: {secret_role}")
    else:
        await ctx.send(f"{ctx.author.mention} You do not have the role: {secret_role}")

@bot.command()
async def poll(ctx, *, question):
    embed = discord.Embed(title="Poll :-", description=question, color=discord.Color.blue())
    poll_message = await ctx.send(embed=embed)
    await poll_message.add_reaction("👍")
    await poll_message.add_reaction("👎")

@bot.command()
async def sync(ctx):
    guild = discord.Object(id=GUILD_ID)
    tree.copy_global_to(guild=guild)
    await tree.sync(guild=guild)
    await ctx.send(f"Commands synced to guild {GUILD_ID}!")

@tree.command(name="daily", description="Claim your daily coins", guild=discord.Object(id=GUILD_ID))
async def daily_slash(interaction: discord.Interaction):
    try:
        user_id = interaction.user.id
        user_data = get_user_currency(user_id)
        balance = user_data.get("balance", 0)
        
        if can_claim_daily(user_id):
            new_balance = balance + 100
            claim_time = datetime.utcnow()
            next_claim = claim_time + timedelta(hours=24)
            
            set_user_currency(user_id, balance=new_balance, last_daily=claim_time.isoformat())
            daily_reminders[user_id] = next_claim  
            
            embed = discord.Embed(
                color=discord.Color.gold(),
                description=f"**You claimed your daily reward of 100 Soul coins**"
            )
            
            # Format current time
            timestamp = datetime.utcnow()
            formatted_time = timestamp.strftime("Today at %H:%M")
            
            embed.set_author(
                name=f"{interaction.user.display_name} • {formatted_time}",
                icon_url=interaction.user.display_avatar.url
            )
            
            # Add reminder information
            next_claim_time = next_claim.strftime("%Y-%m-%d at %H:%M UTC")
            embed.set_footer(text=f"Reminder scheduled! You'll get a DM at {next_claim_time}")
            
            await interaction.response.send_message(embed=embed)
        else:
            user_data = get_user_currency(user_id)
            last_daily = user_data.get("last_daily")
            last_time = datetime.fromisoformat(last_daily)
            next_claim = last_time + timedelta(hours=24)
            time_left = next_claim - datetime.utcnow()
            
            hours, remainder = divmod(time_left.seconds, 3600)
            minutes = remainder // 60
            
            if user_id not in daily_reminders:
                daily_reminders[user_id] = next_claim
                reminder_note = "\n\nI'll DM you when it's time to claim again!"
            else:
                reminder_note = ""
                
            await interaction.response.send_message(
                f"⏰ You've already claimed today! Come back in {hours}h {minutes}m.{reminder_note}",
                ephemeral=True
            )
    except Exception as e:
        print(f"Daily command error: {e}")
        if not interaction.response.is_done():
            await interaction.response.send_message(
                "❌ An error occurred. Please try again later.",
                ephemeral=True
            )

@tree.command(name="balance", description="Check your coin balance", guild=discord.Object(id=GUILD_ID))
async def balance_slash(interaction: discord.Interaction):
    try:
        user_id = interaction.user.id
        user_data = get_user_currency(user_id)
        balance = user_data.get("balance", 0)
        
        formatted_balance = "{:,}".format(balance)
        
        embed = discord.Embed(
            color=discord.Color.blue()
        )
        
        embed.set_author(
            name=interaction.user.display_name,
            icon_url=interaction.user.display_avatar.url
        )
        
        embed.add_field(
            name="Balance",
            value=f"You have **{formatted_balance}** Soul coins",
            inline=False
        )
        
        await interaction.response.send_message(embed=embed, ephemeral=True)
    except Exception as e:
        print(f"Balance command error: {e}")
        if not interaction.response.is_done():
            await interaction.response.send_message(
                "❌ Couldn't fetch balance. Please try again later.",
                ephemeral=True
            )

@tree.command(name="shop", description="View available roles for purchase", guild=discord.Object(id=GUILD_ID))
async def shop_slash(interaction: discord.Interaction):
    try:
        embed = discord.Embed(
            title="🏪 Role Shop",
            description="Buy special roles with your coins!",
            color=discord.Color.gold()
        )
        
        for role_name, price in SHOP_ROLES.items():
            embed.add_field(
                name=role_name,
                value=f"{price} coins",
                inline=False
            )
        
        embed.set_footer(text="Use /buy to purchase a role")
        await interaction.response.send_message(embed=embed)
    except Exception as e:
        print(f"Shop command error: {e}")
        if not interaction.response.is_done():
            await interaction.response.send_message(
                "❌ Couldn't load shop. Please try again later.",
                ephemeral=True
            )

@tree.command(name="buy", description="Purchase a role from the shop", guild=discord.Object(id=GUILD_ID))
@app_commands.describe(role_name="The role you want to buy")
async def buy_slash(interaction: discord.Interaction, role_name: str):
    try:
        user_id = interaction.user.id
        role_name = role_name.strip()
        
        await interaction.response.defer(thinking=True, ephemeral=True)
        
        if role_name not in SHOP_ROLES:
            valid_roles = ", ".join(SHOP_ROLES.keys())
            await interaction.followup.send(
                f"❌ Invalid role! Available roles: {valid_roles}",
                ephemeral=True
            )
            return
        
        user_data = get_user_currency(user_id)
        balance = user_data.get("balance", 0)
        price = SHOP_ROLES[role_name]
        
        if balance < price:
            await interaction.followup.send(
                f"❌ Insufficient funds! You need {price} coins but only have {balance}.",
                ephemeral=True
            )
            return
        
        role = discord.utils.get(interaction.guild.roles, name=role_name)
        if not role:
            await interaction.followup.send(
                f"❌ Error: The {role_name} role doesn't exist in this server",
                ephemeral=True
            )
            return
        
        new_balance = balance - price
        set_user_currency(user_id, balance=new_balance)
        await interaction.user.add_roles(role)
        
        await interaction.followup.send(
            f"✅ Success! You've purchased the {role_name} role for {price} coins. "
            f"New balance: {new_balance}",
            ephemeral=True
        )
    except discord.Forbidden:
        await interaction.followup.send(
            "❌ I don't have permission to assign roles. Please check my role position!",
            ephemeral=True
        )
    except Exception as e:
        print(f"Buy command error: {e}")
        await interaction.followup.send(
            "❌ An error occurred during purchase. Please try again later.",
            ephemeral=True
        )

@tree.command(name="coinflip", description="Bet coins on a coin flip (50/50 chance)", guild=discord.Object(id=GUILD_ID))
@app_commands.describe(amount="Amount to bet")
async def coinflip_slash(interaction: discord.Interaction, amount: int):
    try:
        class CoinFlipDropdown(discord.ui.Select):
            def __init__(self):
                options = [
                    discord.SelectOption(label="Heads", emoji="🪙", description="Choose heads side"),
                    discord.SelectOption(label="Tails", emoji="🪙", description="Choose tails side")
                ]
                super().__init__(
                    placeholder="Choose heads or tails...",
                    min_values=1,
                    max_values=1,
                    options=options
                )
            
            async def callback(self, dropdown_interaction: discord.Interaction):
                if dropdown_interaction.user.id != interaction.user.id:
                    await dropdown_interaction.response.send_message(
                        "❌ This isn't your coin flip!", 
                        ephemeral=True
                    )
                    return
                    
                self.view.choice = self.values[0].lower()
                await dropdown_interaction.response.defer()
                self.view.stop()
        
        class CoinFlipView(discord.ui.View):
            def __init__(self, bet_amount):
                super().__init__(timeout=30.0)
                self.choice = None
                self.bet_amount = bet_amount
                self.add_item(CoinFlipDropdown())
                
            async def on_timeout(self):
                for child in self.children:
                    child.disabled = True
                await interaction.edit_original_response(view=self)
        
        if amount <= 0:
            await interaction.response.send_message(
                "❌ Bet amount must be positive!",
                ephemeral=True
            )
            return
            
        user_id = interaction.user.id
        user_data = get_user_currency(user_id)
        balance = user_data.get("balance", 0)
        
        if balance < amount:
            await interaction.response.send_message(
                f"❌ Insufficient funds! You only have {balance} coins",
                ephemeral=True
            )
            return
            
        embed = discord.Embed(
            title="🪙 Coin Flip",
            description=f"{interaction.user.mention} is betting **{amount}** coins!",
            color=discord.Color.gold()
        )
        embed.set_author(
            name=interaction.user.display_name,
            icon_url=interaction.user.display_avatar.url
        )
        embed.add_field(
            name="Make your choice",
            value="Select Heads or Tails from the dropdown",
            inline=False
        )
        embed.set_thumbnail(url="https://c.tenor.com/UKVoV_IPOKYAAAAC/tenor.gif")  
        embed.set_footer(text="You have 30 seconds to choose")
        
        view = CoinFlipView(amount)
        await interaction.response.send_message(embed=embed, view=view)
        await view.wait()
        
        if view.choice is None:
            timeout_embed = discord.Embed(
                title="⏰ Coin Flip Expired",
                description="You took too long to choose!",
                color=discord.Color.red()
            )
            timeout_embed.set_author(
                name=interaction.user.display_name,
                icon_url=interaction.user.display_avatar.url
            )
            await interaction.edit_original_response(embed=timeout_embed, view=None)
            return
            
        result = random.choice(["heads", "tails"])
        win = (view.choice == result)
        
        if win:
            new_balance = balance + amount
            outcome = f"🎉 **You won!** +{amount} coins"
            result_color = discord.Color.green()
        else:
            new_balance = balance - amount
            outcome = f"💸 **You lost!** -{amount} coins"
            result_color = discord.Color.red()
        
        set_user_currency(user_id, balance=new_balance)
        
        result_embed = discord.Embed(
            title=f"🪙 Coin Flip Result: {result.capitalize()}!",
            color=result_color,
            description="` Clink!` The coin lands..."
        )
        
        result_embed.set_author(
            name=interaction.user.display_name,
            icon_url=interaction.user.display_avatar.url
        )
    
        result_embed.add_field(
            name="Your Choice",
            value=view.choice.capitalize(),
            inline=True
        )
        result_embed.add_field(
            name="Actual Result",
            value=result.capitalize(),
            inline=True
        )
        result_embed.add_field(
            name="Outcome",
            value=outcome,
            inline=False
        )
        result_embed.add_field(
            name="New Balance",
            value=f"{new_balance} coins",
            inline=False
        )
        
        # Add win/loss footer
        if win:
            result_embed.set_footer(text="Congratulations! Lady luck is on your side!")
        else:
            result_embed.set_footer(text="Better luck next time!")
        
        await interaction.edit_original_response(embed=result_embed, view=None)
        
    except Exception as e:
        print(f"Coinflip command error: {e}")
        if not interaction.response.is_done():
            await interaction.response.send_message(
                "❌ An error occurred during the coinflip. Please try again later.",
                ephemeral=True
            )
        else:
            await interaction.followup.send(
                "❌ An error occurred during the coinflip. Please try again later.",
                ephemeral=True
            )

@tree.command(name="avatar", description="Display a user's full avatar in high resolution", guild=discord.Object(id=GUILD_ID))
@app_commands.describe(
    user="The user whose avatar you want to see",
    public="Whether to show the avatar to everyone in the channel"
)
async def avatar_slash(
    interaction: discord.Interaction,
    user: discord.Member = None,
    public: bool = False
):
    try:
        target_user = user or interaction.user
        
        avatar_url = target_user.display_avatar.with_size(1024).url
        
        embed = discord.Embed(
            title=f"{target_user.display_name}'s Avatar",
            color=discord.Color.blue()
        )
        
        embed.set_image(url=avatar_url)
        
        embed.description = f"[Avatar URL]({avatar_url})"
        
        embed.set_footer(text=f"Requested by {interaction.user.display_name}", 
                         icon_url=interaction.user.display_avatar.url)
        
        await interaction.response.send_message(embed=embed, ephemeral=not public)
        
    except Exception as e:
        print(f"Avatar command error: {e}")
        if not interaction.response.is_done():
            await interaction.response.send_message(
                "❌ Couldn't fetch avatar. Please try again later.",
                ephemeral=True
            )


@tree.command(name="level", description="Check your level progress", guild=discord.Object(id=GUILD_ID))
@app_commands.describe(user="Who to check (leave blank for yourself)")
async def level_slash(interaction: discord.Interaction, user: discord.User = None):
    try:
        target_user = user or interaction.user
        user_data = get_user_currency(target_user.id)
        current_level = user_data['level']
        current_xp = user_data['xp']
        next_level_xp = calculate_required_xp(current_level)
        
        progress_percent = min(100, (current_xp / next_level_xp) * 100)
        remaining_xp = max(0, next_level_xp - current_xp)
        
        progress_bar = f"`{'█' * int(progress_percent/10)}{'░' * (10 - int(progress_percent/10))}` {progress_percent:.1f}%"
        
        next_milestone = next((lvl for lvl in sorted(LEVEL_ROLES.keys()) if lvl > current_level), None)
        
        embed = discord.Embed(
            color=discord.Color.blurple(),
            description=f"**{target_user.display_name}'s Cultivation Journey**\n"
        )
        
        embed.add_field(
            name=f"Level {current_level} • {LEVEL_ROLES.get(current_level, '')}",
            value=(
                f"{progress_bar}\n"
                f"**XP:** {current_xp}/{next_level_xp}\n"
                f"**Remaining:** {remaining_xp} XP\n"
            ),
            inline=False
        )
        
        if next_milestone:
            embed.add_field(
                name="Next Goal",
                value=f"`Level {next_milestone}` {LEVEL_ROLES[next_milestone]}",
                inline=True
            )
        
        leaderboard = get_leaderboard(interaction.guild, "levels")
        rank = next((i+1 for i, (m, _, _) in enumerate(leaderboard) if m.id == target_user.id), None)
        if rank:
            embed.add_field(
                name="Server Rank",
                value=f"`#{rank}`",
                inline=True
            )
        
        embed.set_thumbnail(url=target_user.display_avatar.url)
        embed.set_footer(text=f"Checked • {datetime.now().strftime('%m/%d %H:%M')}")
        
        await interaction.response.send_message(embed=embed)
        
    except Exception as e:
        print(f"Level command error: {e}")
        await interaction.response.send_message(
            "Couldn't check level right now. Try again later!",
            ephemeral=True
        )
@tree.command(name="leaderboard", description="Show top players in the server", guild=discord.Object(id=GUILD_ID))
@app_commands.choices(leaderboard_type=[
    app_commands.Choice(name="Coins", value="coins"),
    app_commands.Choice(name="Levels", value="levels")
])
async def leaderboard_slash(interaction: discord.Interaction, leaderboard_type: app_commands.Choice[str]):
    try:
        await interaction.response.defer()
        
        leaderboard_data = get_leaderboard(interaction.guild, leaderboard_type.value)
        
        if leaderboard_type.value == "coins":
            title = "🏆 Soul Coins Leaderboard"
            color = discord.Color.gold()
        else:
            title = "🏆 Level Leaderboard"
            color = discord.Color.blue()
        
        embed = discord.Embed(
            title=title,
            color=color,
            timestamp=datetime.utcnow()
        )
        
        if not leaderboard_data:
            embed.description = "No data available yet!"
        else:
            top_player = leaderboard_data[0][0]
            embed.set_thumbnail(url=top_player.display_avatar.url)
            
            medals = ["🥇", "🥈", "🥉"]
            
            for rank, (member, value, level) in enumerate(leaderboard_data, 1):
                if leaderboard_type.value == "coins":
                    display_value = f"{value} coins"
                    line = f"{medals[rank-1] if rank <= 3 else f'`#{rank}`'} {member.mention} - **{value:,}** coins"
                else:
                    user_data = get_user_currency(member.id)
                    current_xp = user_data['xp']
                    next_xp = calculate_required_xp(level)
                    display_value = f"Level {level} ({current_xp}/{next_xp} XP)"
                    line = f"{medals[rank-1] if rank <= 3 else f'`#{rank}`'} {member.mention} - **Level {level}**"
                
                embed.add_field(
                    name=f"{medals[rank-1] if rank <= 3 else f'#{rank}'} {member.display_name}",
                    value=display_value,
                    inline=False
                )
        
        embed.set_footer(text=f"Showing top {len(leaderboard_data)} players")
        
        await interaction.followup.send(embed=embed)
    except Exception as e:
        print(f"Leaderboard command error: {e}")
        await interaction.followup.send(
            "❌ Couldn't load leaderboard. Please try again later."
        )
    
@tree.command(name="ban", description="Ban a member from the server", guild=discord.Object(id=GUILD_ID))
@app_commands.describe(
    user="User to ban",
    reason="Reason for ban (optional)",
    delete_messages="Delete message history (0-7 days)"
)
async def ban_slash(
    interaction: discord.Interaction,
    user: discord.User,
    reason: str = "No reason provided",
    delete_messages: int = 0
):
    try:
        has_permission = any(role.name in MODERATION_ROLES for role in interaction.user.roles)
        
        if not has_permission:
            await interaction.response.send_message(
                "❌ You don't have permission to use this command!",
                ephemeral=True
            )
            return
            
        if delete_messages < 0 or delete_messages > 7:
            await interaction.response.send_message(
                "⚠️ Message deletion must be between 0-7 days!",
                ephemeral=True
            )
            return

        member = interaction.guild.get_member(user.id)
        
        if user.id == interaction.user.id:
            await interaction.response.send_message(
                "❌ You cannot ban yourself!",
                ephemeral=True
            )
            return
            
        if user.bot:
            await interaction.response.send_message(
                "❌ I cannot ban other bots!",
                ephemeral=True
            )
            return
            
        if member:
            if interaction.user.top_role.position <= member.top_role.position:
                await interaction.response.send_message(
                    "❌ You cannot ban members with equal or higher rank!",
                    ephemeral=True
                )
                return

        embed = discord.Embed(
            title="🔨 Member Banned",
            color=discord.Color.dark_red(),
            timestamp=discord.utils.utcnow()
        )
        embed.add_field(name="User", value=f"{user.mention} ({user.name}#{user.discriminator})", inline=True)
        embed.add_field(name="Message History", value=f"Deleted: {delete_messages} days", inline=True)
        embed.add_field(name="Reason", value=reason, inline=False)
        embed.add_field(name="Moderator", value=interaction.user.mention, inline=False)
        embed.set_footer(text=f"ID: {user.id}")

        try:
            dm_embed = discord.Embed(
                title="🚫 You've been banned",
                description=f"From **{interaction.guild.name}**",
                color=discord.Color.dark_red()
            )
            dm_embed.add_field(name="Reason", value=reason, inline=False)
            dm_embed.add_field(name="Moderator", value=interaction.user.display_name, inline=False)
            dm_embed.add_field(name="Message History", value=f"Deleted: {delete_messages} days", inline=True)
            dm_embed.set_footer(text="Contact moderators if you wish to appeal")
            await user.send(embed=dm_embed)
        except discord.Forbidden:
            pass 

        await interaction.guild.ban(
            user, 
            reason=f"{reason} | By {interaction.user}",
            delete_message_days=delete_messages
        )
        
        await interaction.response.send_message(embed=embed)
        
        print(f"[BAN] {user} banned by {interaction.user} | Delete: {delete_messages}d | Reason: {reason}")
        
    except discord.Forbidden:
        await interaction.response.send_message(
            "❌ I don't have permission to ban members!",
            ephemeral=True
        )
    except Exception as e:
        print(f"Ban command error: {e}")
        await interaction.response.send_message(
            "❌ An error occurred while banning the user.",
            ephemeral=True
        )

@tree.command(name="kick", description="Kick a member from the server", guild=discord.Object(id=GUILD_ID))
@app_commands.describe(
    member="Member to kick",
    reason="Reason for kick (optional)"
)
async def kick_slash(
    interaction: discord.Interaction,
    member: discord.Member,
    reason: str = "No reason provided"
):
    try:
        has_permission = any(role.name in MODERATION_ROLES for role in interaction.user.roles)
        
        if not has_permission:
            await interaction.response.send_message(
                "❌ You don't have permission to use this command!",
                ephemeral=True
            )
            return
            
        if member.id == interaction.user.id:
            await interaction.response.send_message(
                "❌ You cannot kick yourself!",
                ephemeral=True
            )
            return
            
        if member.bot:
            await interaction.response.send_message(
                "❌ I cannot kick other bots!",
                ephemeral=True
            )
            return
            
        if interaction.user.top_role.position <= member.top_role.position:
            await interaction.response.send_message(
                "❌ You cannot kick members with equal or higher rank!",
                ephemeral=True
            )
            return

        embed = discord.Embed(
            title="👢 Member Kicked",
            color=discord.Color.red(),
            timestamp=discord.utils.utcnow()
        )
        embed.add_field(name="Member", value=f"{member.mention} ({member.display_name})", inline=True)
        embed.add_field(name="Reason", value=reason, inline=False)
        embed.add_field(name="Moderator", value=interaction.user.mention, inline=False)
        embed.set_footer(text=f"ID: {member.id}")

        try:
            dm_embed = discord.Embed(
                title="🚫 You've been kicked",
                description=f"From **{interaction.guild.name}**",
                color=discord.Color.red()
            )
            dm_embed.add_field(name="Reason", value=reason, inline=False)
            dm_embed.add_field(name="Moderator", value=interaction.user.display_name, inline=False)
            dm_embed.set_footer(text="Contact moderators if you wish to appeal")
            await member.send(embed=dm_embed)
        except discord.Forbidden:
            pass  

        await member.kick(reason=reason)
        
        await interaction.response.send_message(embed=embed)
        
        print(f"[KICK] {member} kicked by {interaction.user} for: {reason}")
        
    except discord.Forbidden:
        await interaction.response.send_message(
            "❌ I don't have permission to kick members!",
            ephemeral=True
        )
    except Exception as e:
        print(f"Kick command error: {e}")
        await interaction.response.send_message(
            "❌ An error occurred while kicking the member.",
            ephemeral=True
        )

@tree.command(name="ping", description="Check bot latency")
async def ping(interaction: discord.Interaction):
    latency = round(bot.latency * 1000)
    await interaction.response.send_message(f"🏓 Pong! Latency: {latency}ms")

    
@tree.command(name="timeout", description="Timeout a member", guild=discord.Object(id=GUILD_ID))
@app_commands.describe(
    member="Member to timeout",
    duration="Duration in minutes (1-40320)",
    reason="Reason for timeout (optional)"
)
async def timeout_slash(
    interaction: discord.Interaction,
    member: discord.Member,
    duration: int,
    reason: str = "No reason provided"
):
    try:
        has_permission = any(role.name in MODERATION_ROLES for role in interaction.user.roles)
        
        if not has_permission:
            await interaction.response.send_message(
                "❌ You don't have permission to use this command!",
                ephemeral=True
            )
            return
        
        if duration < 1 or duration > 40320:  
            await interaction.response.send_message(
                "⚠️ Duration must be between 1 minute and 28 days (40320 minutes)",
                ephemeral=True
            )
            return
        
        duration_seconds = duration * 60
        
        await member.timeout(discord.utils.utcnow() + timedelta(seconds=duration_seconds), reason=reason)
        
        embed = discord.Embed(
            title="⏰ Member Timed Out",
            color=discord.Color.orange(),
            timestamp=discord.utils.utcnow()
        )
        embed.add_field(name="Member", value=member.mention, inline=True)
        embed.add_field(name="Duration", value=f"{duration} minutes", inline=True)
        embed.add_field(name="Reason", value=reason, inline=False)
        embed.add_field(name="Moderator", value=interaction.user.mention, inline=False)
        
        await interaction.response.send_message(embed=embed)
        
        try:
            dm_embed = discord.Embed(
                title="⏰ You've been timed out",
                description=f"In **{interaction.guild.name}**",
                color=discord.Color.orange()
            )
            dm_embed.add_field(name="Duration", value=f"{duration} minutes", inline=True)
            dm_embed.add_field(name="Reason", value=reason, inline=True)
            dm_embed.add_field(name="Moderator", value=interaction.user.display_name, inline=False)
            dm_embed.set_footer(text="Contact moderators if you believe this was a mistake")
            await member.send(embed=dm_embed)
        except discord.Forbidden:
            pass  
        
    except discord.Forbidden:
        await interaction.response.send_message(
            "❌ I don't have permission to timeout members!",
            ephemeral=True
        )
    except Exception as e:
        print(f"Timeout command error: {e}")
        await interaction.response.send_message(
            "❌ An error occurred while timing out the member.",
            ephemeral=True
        )

@tree.command(name="pay", description="Donate soul coins to another user", guild=discord.Object(id=GUILD_ID))
@app_commands.describe(
    user="The user you want to donate to",
    amount="Amount of soul coins to donate"
)
async def pay_slash(interaction: discord.Interaction, user: discord.Member, amount: int):
    try:
        await interaction.response.defer(ephemeral=True)
        
        sender_id = interaction.user.id
        recipient_id = user.id
        
        if amount <= 0:
            await interaction.followup.send(
                "❌ Donation amount must be a positive number!",
                ephemeral=True
            )
            return
            
        if sender_id == recipient_id:
            await interaction.followup.send(
                "❌ You can't donate to yourself!",
                ephemeral=True
            )
            return
            
        if user.bot:
            await interaction.followup.send(
                "❌ Bots don't need soul coins!",
                ephemeral=True
            )
            return
           
        sender_data = get_user_currency(sender_id)
        sender_balance = sender_data.get("balance", 0)
        
        if sender_balance < amount:
            await interaction.followup.send(
                f"❌ Insufficient funds! You only have {sender_balance} coins",
                ephemeral=True
            )
            return
            
        recipient_data = get_user_currency(recipient_id)
        recipient_balance = recipient_data.get("balance", 0)
        
        set_user_currency(sender_id, balance=sender_balance - amount)
        set_user_currency(recipient_id, balance=recipient_balance + amount)
        
        formatted_amount = "{:,}".format(amount)
        new_sender_balance = "{:,}".format(sender_balance - amount)
        
        embed = discord.Embed(
            title="💸 Donation Successful!",
            description=f"You donated **{formatted_amount}** soul coins to {user.mention}",
            color=discord.Color.green()
        )
        embed.add_field(
            name="Your New Balance",
            value=f"{new_sender_balance} coins",
            inline=False
        )
        embed.set_footer(text="Generosity increases your karma!")
        
        await interaction.followup.send(embed=embed)
        
        if not isinstance(interaction.channel, discord.DMChannel):
            try:
                recipient_embed = discord.Embed(
                    title="🎉 You Received a Donation!",
                    description=f"{interaction.user.mention} sent you **{formatted_amount}** soul coins!",
                    color=discord.Color.gold()
                )
                recipient_embed.add_field(
                    name="Your New Balance",
                    value=f"{recipient_balance + amount} coins",
                    inline=False
                )
                await user.send(embed=recipient_embed)
            except discord.Forbidden:
                pass  
        
    except Exception as e:
        print(f"Pay command error: {e}")
        await interaction.followup.send(
            "❌ An error occurred during the transaction. Please try again later.",
            ephemeral=True
        )

@tree.command(name="invite", description="Get the server invite link", guild=discord.Object(id=GUILD_ID))
async def invite_slash(interaction: discord.Interaction):
    try:
        invite_link = os.getenv('INVITE_LINK')
        
        if not invite_link:
            invite_link = "https://discord.gg/example"
            print("Warning: INVITE_LINK environment variable not set. Using fallback link.")
        
        embed = discord.Embed(
            title="Join Mysterious Cult!",
            description="Click the link below to become sacr- i mean members of our cult!",
            color=discord.Color.blurple()
        )
        
        embed.add_field(
            name="Invite Link",
            value=f"[Click here to join]({invite_link})",
            inline=False
        )

        embed.add_field(
            name="Server Rules",
            value="• Be respectful\n• No spamming\n• Spread the word about our cult!",
            inline=False
        )
        
        member_count = interaction.guild.member_count
        embed.set_footer(text=f"Currently {member_count} members")
        
        if interaction.guild.icon:
            embed.set_thumbnail(url=interaction.guild.icon.url)
        
        await interaction.response.send_message(embed=embed)
        
    except Exception as e:
        print(f"Invite command error: {e}")
        await interaction.response.send_message(
            "❌ Couldn't retrieve invite link. Please contact an admin.",
            ephemeral=True
        )

@tree.command(name="userinfo", description="View detailed information about a user", guild=discord.Object(id=GUILD_ID))
@app_commands.describe(user="The user to get information about")
async def userinfo_slash(interaction: discord.Interaction, user: discord.Member = None):
    try:
        target = user or interaction.user
        await interaction.response.defer()
        
        user_data = get_user_currency(target.id)
        balance = user_data.get("balance", 0)
        level = user_data.get("level", 1)
        xp = user_data.get("xp", 0)
        
        next_level_xp = calculate_required_xp(level)
        xp_percent = min(100, (xp / next_level_xp) * 100) if next_level_xp > 0 else 0
        
        created_at = target.created_at.strftime("%b %d, %Y")
        joined_at = target.joined_at.strftime("%b %d, %Y")
        
        now_utc = discord.utils.utcnow()
        time_on_server = (now_utc - target.joined_at).days
        
        roles = [role for role in target.roles if role.name != "@everyone"]
        roles_str = ", ".join([role.mention for role in roles]) if roles else "None"
        
        if len(roles_str) > 1024:
            roles_str = roles_str[:1000] + "..."
        
        purchased_roles = []
        for role_name in SHOP_ROLES:
            if discord.utils.get(target.roles, name=role_name):
                purchased_roles.append(role_name)
        
        embed = discord.Embed(
            title=f"👤 {target.display_name}'s Information",
            color=target.color if target.color != discord.Color.default() else discord.Color.blue(),
            timestamp=now_utc
        )
        
        embed.set_thumbnail(url=target.display_avatar.url)
        embed.add_field(
            name="Account Info",
            value=(
                f"**Username:** {target}\n"
                f"**ID:** {target.id}\n"
                f"**Account Created:** {created_at}\n"
                f"**Joined Server:** {joined_at} ({time_on_server} days ago)"
            ),
            inline=False
        )
        
        embed.add_field(
            name="Economy & Sect",
            value=(
                f"**Soul Coins:** {balance}\n"
                f"**Level:** {level}\n"
                f"**XP:** {xp}/{next_level_xp} ({xp_percent:.1f}%)\n"
                f"**Purchased Roles:** {', '.join(purchased_roles) or 'None'}"
            ),
            inline=True
        )
        
        embed.add_field(
            name="Status & Permissions",
            value=(
                f"**Status:** {str(target.status).title()}\n"
                f"**Device:** {', '.join([str(device).title() for device in target.mobile_status if device != discord.Status.offline]) or 'Offline'}\n"
                f"**Top Role:** {target.top_role.mention}\n"
                f"**Admin:** {'✅' if target.guild_permissions.administrator else '❌'}"
            ),
            inline=True
        )
        
        embed.add_field(
            name=f"Roles ({len(roles)})",
            value=roles_str if roles_str else "No roles",
            inline=False
        )
        
        embed.set_footer(
            text=f"Requested by {interaction.user.display_name}",
            icon_url=interaction.user.display_avatar.url
        )
        
        await interaction.followup.send(embed=embed)
        
    except Exception as e:
        print(f"Userinfo command error: {e}")
        await interaction.followup.send(
            "❌ An error occurred while fetching user information.",
            ephemeral=True
        )


@tree.command(name="cupgame", description="Bet on which cup the ball is under (3x payout)", guild=discord.Object(id=GUILD_ID))
@app_commands.describe(amount="Amount to bet")
async def cupgame_slash(interaction: discord.Interaction, amount: int):
    try:
        class CupGameButton(discord.ui.Button):
            def __init__(self, cup_number: int):
                super().__init__(
                    label=f"Cup {cup_number}",
                    style=discord.ButtonStyle.blurple,
                    emoji="🥤"
                )
                self.cup_number = cup_number
            
            async def callback(self, button_interaction: discord.Interaction):
                if button_interaction.user.id != interaction.user.id:
                    await button_interaction.response.send_message(
                        "❌ This isn't your cup game!", 
                        ephemeral=True
                    )
                    return
                    
                self.view.choice = self.cup_number
                await button_interaction.response.defer()
                self.view.stop()
        
        class CupGameView(discord.ui.View):
            def __init__(self, bet_amount):
                super().__init__(timeout=30.0)
                self.choice = None
                self.bet_amount = bet_amount
                for i in range(1, 4):
                    self.add_item(CupGameButton(i))
                
            async def on_timeout(self):
                for child in self.children:
                    child.disabled = True
                await interaction.edit_original_response(view=self)
        
        if amount <= 0:
            await interaction.response.send_message(
                "❌ Bet amount must be positive!",
                ephemeral=True
            )
            return
            
        user_id = interaction.user.id
        user_data = get_user_currency(user_id)
        balance = user_data.get("balance", 0)
        
        if balance < amount:
            await interaction.response.send_message(
                f"❌ Insufficient funds! You only have {balance} coins",
                ephemeral=True
            )
            return
            
        # Create animated embed
        embed = discord.Embed(
            title="🎮 Cup Game",
            description=(
                f"{interaction.user.mention} is betting **{amount}** coins!\n\n"
                "🥤 🥤 🥤\n"
                "The ball is under one of these cups...\n"
                "Which one will you choose?"
            ),
            color=discord.Color.gold()
        )
        embed.set_author(
            name=interaction.user.display_name,
            icon_url=interaction.user.display_avatar.url
        )
        embed.set_footer(text="You have 30 seconds to choose")
        
        view = CupGameView(amount)
        await interaction.response.send_message(embed=embed, view=view)
        await view.wait()
        
        if view.choice is None:
            timeout_embed = discord.Embed(
                title="⏰ Cup Game Expired",
                description="You took too long to choose!",
                color=discord.Color.red()
            )
            await interaction.edit_original_response(embed=timeout_embed, view=None)
            return
            
        # Determine winning cup
        winning_cup = random.randint(1, 3)
        win = (view.choice == winning_cup)
        
        # Generate result description
        cups_display = []
        for i in range(1, 4):
            if i == winning_cup:
                cups_display.append("🔴" if win and i == view.choice else "⚪")
            else:
                cups_display.append("❌" if i == view.choice else "🥤")
        
        # Calculate outcome
        if win:
            winnings = amount * 3
            new_balance = balance + winnings
            outcome = f"🎉 **You won!** +{winnings} coins"
            result_color = discord.Color.green()
        else:
            new_balance = balance - amount
            outcome = f"💸 **You lost!** -{amount} coins"
            result_color = discord.Color.red()
        
        set_user_currency(user_id, balance=new_balance)
        
        # Create result embed
        result_embed = discord.Embed(
            title=f"🎮 Cup Game Results",
            color=result_color,
            description=(
                f"{' '.join(cups_display)}\n\n"
                f"**The ball was under cup #{winning_cup}!**\n"
                f"You chose cup #{view.choice}"
            )
        )
        result_embed.add_field(name="Outcome", value=outcome, inline=False)
        result_embed.add_field(name="New Balance", value=f"{new_balance} coins", inline=False)
        result_embed.set_author(
            name=interaction.user.display_name,
            icon_url=interaction.user.display_avatar.url
        )
        
        # Add win/loss footer
        if win:
            result_embed.set_footer(text="Congratulations! Your intuition was spot on!")
        else:
            result_embed.set_footer(text="Better luck next time!")
        
        await interaction.edit_original_response(embed=result_embed, view=None)
        
    except Exception as e:
        print(f"Cup game command error: {e}")
        if not interaction.response.is_done():
            await interaction.response.send_message(
                "❌ An error occurred. Please try again later.",
                ephemeral=True
            )
        else:
            await interaction.followup.send(
                "❌ An error occurred. Please try again later.",
                ephemeral=True
            )
            
@tree.command(name="choose-sect", description="Select your permanent Sect", guild=discord.Object(id=GUILD_ID))
async def choose_role(interaction: discord.Interaction):
    try:
        if has_chosen_role(interaction.user.id):
            await interaction.response.send_message(
                "❌ You've already chosen a permanent Sect and cannot change it!",
                ephemeral=True
            )
            return
            
        embed = discord.Embed(
            title="Choose Your Path",
            description="Select your permanent Sect from the dropdown below.\n\n"
                        "**Warning:** This is a one-time choice and cannot be changed later!",
            color=discord.Color.blue()
        )
        
        for role_name, (emoji, description) in ROLE_MENU_OPTIONS.items():
            embed.add_field(
                name=f"{emoji} {role_name}",
                value=description,
                inline=False
            )
        
        view = RoleSelectView()
        
        await interaction.response.send_message(embed=embed, view=view, ephemeral=True)
        view.message = await interaction.original_response()
        
    except Exception as e:
        print(f"Role menu error: {e}")
        await interaction.response.send_message(
            "❌ Failed to load sect selection. Please try again later.",
            ephemeral=True
        )
        
@tree.command(name="pet-roles", description="Choose pet roles", guild=discord.Object(id=GUILD_ID))
async def get_role(interaction: discord.Interaction):
    try:
        if has_button_choice(interaction.user.id):
            await interaction.response.send_message(
                "❌ You've already chosen a role and cannot change it!",
                ephemeral=True
            )
            return
            
        embed = discord.Embed(
            title="Choose Your Identity",
            description="Select one of the roles below to customize your experience!",
            color=discord.Color.blue()
        )
        
        for role_name, role_data in BUTTON_ROLES.items():
            embed.add_field(
                name=f"{role_data['emoji']} {role_name}",
                value=role_data["description"],
                inline=False
            )
        
        embed.set_footer(text="This is a permanent choice - choose wisely!")
        
        view = RoleButtonView()
        
        await interaction.response.send_message(embed=embed, view=view)
        
    except Exception as e:
        print(f"Role button error: {e}")
        await interaction.response.send_message(
            "❌ Failed to load role selection. Please try again later.",
            ephemeral=True
        )

try:
    bot.run(TOKEN, log_handler=handler, log_level=logging.DEBUG)
except Exception as e:
    print(f"BOT CRASHED: {e}")
    # Attempt to restart after 30 seconds
    import time
    time.sleep(30)
    os.execv(sys.executable, ['python'] + sys.argv)