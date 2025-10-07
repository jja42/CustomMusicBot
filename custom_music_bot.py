import discord
from discord import app_commands
import asyncio
import nacl
import atexit
import os
import imageio_ffmpeg as ffmpeg
from collections import deque
from fuzzywuzzy import process  # Import fuzzywuzzy for string matching
import random

ffmpeg_path = ffmpeg.get_ffmpeg_exe()


#Load Bot Token, Server ID and Music Directory 
with open("BotToken.txt", "r") as f:
    token = f.read().strip()
    
with open("ServerID.txt", "r") as f:
    id_num = f.read().strip()
    
with open("MusicDirectory.txt", "r") as f:
	music_dir = f.read().strip()

intent = discord.Intents.default()

class Bot(discord.Client):
	def __init__(self):
		super().__init__(intents=discord.Intents.default())
		self.synced = False
		self.tree = app_commands.CommandTree(self)
		self.song_queue = deque()  
		self.available_songs = self.load_songs()  
		self.is_looping = False  
		self.current_song = None  
		self.skipping = False

	def load_songs(self):
		"""Load the available songs from the music directory."""
		songs = [f[:-4] for f in os.listdir(music_dir) if f.endswith('.mp3')]
		return songs

	async def on_ready(self):
		await self.wait_until_ready()
		#await self.clear_commands()  #Uncomment to Resync Commands
		if not self.synced:
			await self.tree.sync(guild=discord.Object(id=id_num))
			#await self.tree.sync() #Uncomment to Resync Commands
			self.synced = True
		print("Bot is Online")
        
	async def clear_commands(self):
		#Fetch all existing commands and delete them
		existing_commands = await self.tree.fetch_commands()
		for command in existing_commands:
			print(f"Deleting command: {command.name}")
			await command.delete()

	async def shutdown(self):
		"""Custom shutdown method to disconnect from voice channels."""
		print("Shutting down and disconnecting from voice channels...")
		for vc in self.voice_clients:
			await vc.disconnect()

	def play_next_song(self, voice_client):
		if self.skipping:
			self.skipping = False
			return
		if self.is_looping and self.current_song:
			song_path = os.path.join(music_dir, f"{self.current_song}.mp3")
			if os.path.exists(song_path):
				source = discord.FFmpegPCMAudio(song_path, executable=ffmpeg_path)
				voice_client.play(source, after=lambda e: self.play_next_song(voice_client))
				print(f"Looping: {self.current_song}")
			else:
				print(f"Song '{self.current_song}' not found.")
		"""Play the next song in the queue."""
		if len(self.song_queue) > 0:
			next_song = self.song_queue.popleft()  #Get the next song from the queue
			self.current_song = next_song
			song_path = os.path.join(music_dir, f"{next_song}.mp3")

			if os.path.exists(song_path):
				source = discord.FFmpegPCMAudio(song_path, executable=ffmpeg_path)
				voice_client.play(source, after=lambda e: self.play_next_song(voice_client))  #Play next song after finishing
				print(f"Now playing: {next_song}")
			else:
				print(f"Song '{next_song}' not found.")
				self.play_next_song(voice_client)  #Skip to the next song
		else:
			self.song_queue = deque()

#Create an instance of the bot
client = Bot()

@client.tree.command(name='playsong', description='Play a song')
async def play_song(interaction: discord.Interaction, song_name: str):

	#Find the closest match to the song_name
	best_match, score = process.extractOne(song_name, client.available_songs)

	if score < 80:  #Set a threshold for a good match (higher = more accurate)
		await interaction.response.send_message(f"Sorry, no close match found for '{song_name}'. Please try again.")
		return

	song_path = os.path.join(music_dir, f"{best_match}.mp3")

	if not os.path.exists(song_path):
		await interaction.response.send_message(f"Sorry, the song '{best_match}' does not exist.")
		return

	if interaction.user.voice:
		channel = interaction.user.voice.channel
		try:
			#Connect to the voice channel or use the existing connection
			if interaction.guild.voice_client is None:
				voice_client = await channel.connect()
			else:
				voice_client = interaction.guild.voice_client

			#Add the song to the queue
			client.song_queue.append(best_match)

			#If this is the first song in the queue, start playing it
			if not voice_client.is_playing():
				client.current_song = best_match  #Set current song
				client.play_next_song(voice_client)
				await interaction.response.send_message(f"Now playing: {best_match}")
			else:
				await interaction.response.send_message(f"Added {best_match} to the queue.")
		except discord.ClientException as e:
			await interaction.response.send_message(f"Error: {e}")
	else:
		await interaction.response.send_message("You need to be in a voice channel to play a song.")

@client.tree.command(name='skipsong', description='Skip the current song')
async def skip_song(interaction: discord.Interaction):
	client.skipping = True
	"""Skip the current song and play the next one."""
	voice_client = interaction.guild.voice_client
	if voice_client and voice_client.is_playing():
		voice_client.stop()  #Stop the current song
		client.is_looping = False
		client.play_next_song(voice_client)
		await interaction.response.send_message("Song skipped!")
	else:
		await interaction.response.send_message("No song is currently playing.")

@client.tree.command(name='songqueue', description='Show the current song queue')
async def show_queue(interaction: discord.Interaction):
	"""Show the current song queue."""
	if len(client.song_queue) > 0:
		queue_message = "Upcoming songs:\n" + "\n".join(client.song_queue)
	else:
		queue_message = "The queue is empty."
	await interaction.response.send_message(queue_message)
    
@client.tree.command(name='refreshsongs', description='Refreshes the song list')
async def refresh_songs(interaction: discord.Interaction):
	client.available_songs = client.load_songs()
	await interaction.response.send_message("Song List Refreshed")
    
@client.tree.command(name='loopsong', description='Toggle Looping')
async def loop_song(interaction: discord.Interaction):
	"""Toggles the loop for the current song."""
	bot = client
	if not bot.current_song:
		await interaction.response.send_message("No song is currently playing to loop!")
		return
    
	#Toggle loop state
	bot.is_looping = not bot.is_looping
    
	await interaction.response.send_message(f"Now Looping {bot.current_song}.")

@client.tree.command(guild=discord.Object(id=id_num), name='playrandom', description='Play a random song')
async def play_random(interaction: discord.Interaction):
	if not client.available_songs:
		await interaction.response.send_message("No songs available to play.")
		return

	random_song = random.choice(client.available_songs)
	song_path = os.path.join(music_dir, f"{random_song}.mp3")

	if not os.path.exists(song_path):
		await interaction.response.send_message(f"Oops, the randomly selected song '{random_song}' doesn't exist.")
		return

	if interaction.user.voice:
		channel = interaction.user.voice.channel
		try:
			#Connect to the voice channel or use the existing connection
			if interaction.guild.voice_client is None:
				voice_client = await channel.connect()
			else:
				voice_client = interaction.guild.voice_client

			#Add the song to the queue
			client.song_queue.append(random_song)

			#If this is the first song in the queue, start playing it
			if not voice_client.is_playing():
				client.current_song = random_song
				client.play_next_song(voice_client)
				await interaction.response.send_message(f"Now playing: {random_song}")
			else:
				await interaction.response.send_message(f"Added {random_song} to the queue.")
		except discord.ClientException as e:
			await interaction.response.send_message(f"Error: {e}")
	else:
		await interaction.response.send_message("You need to be in a voice channel to play a song.")

#Cleanup function to handle shutdown
def cleanup():
	asyncio.run(client.shutdown())

atexit.register(cleanup)

# Run the bot
client.run(token)

