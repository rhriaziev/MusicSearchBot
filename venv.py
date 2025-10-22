import asyncio
import logging
import os
import uuid
import re
import httpx 

from aiogram import Bot, Dispatcher, F, types
from aiogram.filters import CommandStart, StateFilter
from aiogram.filters.callback_data import CallbackData
from aiogram.types import FSInputFile, CallbackQuery, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup

import spotipy
from spotipy.oauth2 import SpotifyClientCredentials
import yt_dlp

TG_TOKEN = '8251070037:AAHPol9jaEV_fxakk4CokVSFIj6euu3Qb0A' 
SPOTIFY_ID = 'f393eda06b194ac7a2d9abbce01456e5'
SPOTIFY_SECRET = 'd25a0d5feb5d49e585d6e7ebaabe0bee'
SOUNDCLOUD_CLIENT_ID = 'MHDG7vIKasWstY0FaB07rK5WUoUjjCDC'
SOUNDCLOUD_LIMIT = 10 

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')

try:
    sp = spotipy.Spotify(auth_manager=SpotifyClientCredentials(client_id=SPOTIFY_ID, client_secret=SPOTIFY_SECRET))
except Exception: 
    sp = None

storage = MemoryStorage()
bot = Bot(token=TG_TOKEN) 
dp = Dispatcher(storage=storage)

class SearchStates(StatesGroup):
    waiting_for_query = State() 
    waiting_for_source_selection = State() 
    waiting_for_spotify_query = State() 
    waiting_for_soundcloud_query = State()

class TrackCallbackData(CallbackData, prefix="track"):
    track_id: str

class PaginationCallbackData(CallbackData, prefix="page"):
    query: str
    offset: int
    limit: int
    source: str 

class SoundcloudCallbackData(CallbackData, prefix="sc_track"):
    track_id: int 

class InitialSourceSelect(CallbackData, prefix="init_src"):
    source: str 

def sanitize_filename(name: str) -> str:
    name = re.sub(r'[<>:"/\\|?*]', '', name)
    name = re.sub(r'\s+', '_', name.strip())
    return name[:100]

async def search_soundcloud(query: str, limit: int, offset: int):
    url = "https://api-v2.soundcloud.com/search/tracks"
    
    params = {
        'q': query,
        'limit': limit,
        'offset': offset, 
        'client_id': SOUNDCLOUD_CLIENT_ID,
        'app_version': '1706691452',
        'app_locale': 'en',
    }
    
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            response = await client.get(url, params=params)
            response.raise_for_status() 
            data = response.json()
            
            tracks = [item for item in data.get('collection', []) if item.get('kind') == 'track']
            next_href = data.get('next_href')
            
            return tracks, next_href is not None
            
    except Exception: 
        return [], False

async def get_soundcloud_track_info(track_id: int):
    url = f"https://api-v2.soundcloud.com/tracks/{track_id}"
    params = {'client_id': SOUNDCLOUD_CLIENT_ID}
    
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            response = await client.get(url, params=params)
            response.raise_for_status()
            return response.json()
    except Exception: 
        return None

async def show_source_selection_after_query(chat_id: int, query: str):
    kb = InlineKeyboardBuilder()
    
    kb.button(text="🎧 Искать в Spotify", callback_data=InitialSourceSelect(source='spotify').pack())
    kb.button(text="☁️ Искать в SoundCloud", callback_data=InitialSourceSelect(source='soundcloud').pack())
    
    kb.adjust(2)
    
    text = f"Отлично! Выбери, где искать трек: **{query}**"
    
    await bot.send_message(
        chat_id=chat_id,
        text=text,
        reply_markup=kb.as_markup(),
        parse_mode='Markdown'
    )

@dp.message(CommandStart())
async def start_cmd(msg: types.Message, state: FSMContext):
    await state.clear()
    
    await msg.answer("Привет! Введи **название трека или исполнителя** для поиска.", parse_mode='Markdown')
    
    await state.set_state(SearchStates.waiting_for_query)


@dp.message(SearchStates.waiting_for_query, F.text)
async def find_query(msg: Message, state: FSMContext):
    query = msg.text
    chat_id = msg.chat.id

    await state.update_data(query=query)
    await state.update_data(user_query_message_id=msg.message_id) 
    await state.set_state(SearchStates.waiting_for_source_selection)
    
    await show_source_selection_after_query(chat_id, query)
    
    sent_prompt = await bot.send_message(chat_id, "Выбери источник поиска:")
    await state.update_data(source_select_message_id=sent_prompt.message_id)


@dp.callback_query(InitialSourceSelect.filter())
async def handle_initial_source_selection(cb: CallbackQuery, callback_data: InitialSourceSelect, state: FSMContext):
    await cb.answer()
    
    source = callback_data.source
    chat_id = cb.message.chat.id
    
    user_data = await state.get_data()
    query = user_data.get('query')
    user_query_message_id = user_data.get('user_query_message_id')
    source_select_message_id = cb.message.message_id 
    
    if not query:
        await bot.send_message(chat_id, "Ошибка: Запрос не найден. Начните снова с /start")
        await state.clear()
        return

    if source_select_message_id:
        try:
            await bot.delete_message(chat_id, source_select_message_id)
        except Exception: 
            pass

    temp_msg_id = user_data.get('source_select_message_id')
    if temp_msg_id and temp_msg_id != source_select_message_id:
        try:
            await bot.delete_message(chat_id, temp_msg_id)
        except Exception: 
            pass
            
    if user_query_message_id:
        try:
            await bot.delete_message(chat_id, user_query_message_id)
        except Exception:
            pass
    
    await state.clear()
    
    sent_msg = await bot.send_message(chat_id, f"Начинаю поиск в **{source.capitalize()}** для **{query}**...", parse_mode='Markdown')

    if source == 'spotify':
        await perform_spotify_search_and_send(
            chat_id=chat_id, 
            query=query, 
            offset=0, 
            limit=10, 
            edit_message_id=sent_msg.message_id
        )
    elif source == 'soundcloud':
        await perform_soundcloud_search_and_send(
            chat_id=chat_id, 
            query=query, 
            offset=0, 
            limit=SOUNDCLOUD_LIMIT,
            edit_message_id=sent_msg.message_id
        )
    else:
        await bot.edit_message_text(
            text="Неизвестный источник. Попробуйте снова с /start.",
            chat_id=chat_id,
            message_id=sent_msg.message_id
        )

@dp.message(StateFilter(None), F.text)
async def handle_new_query_after_search(msg: Message, state: FSMContext):
    await state.clear() 
    await state.set_state(SearchStates.waiting_for_query)
    await find_query(msg, state)


async def perform_spotify_search_and_send(chat_id: int, query: str, offset: int, limit: int, edit_message_id: int):
    
    status_text = f"🔍 Поиск Spotify: {query}" + (f" (страница {offset//limit + 1})" if offset > 0 else "") + "..."
    
    await bot.edit_message_text(text=status_text, chat_id=chat_id, message_id=edit_message_id)
        
    if not sp:
        await bot.edit_message_text(
            text="❌ Поиск Spotify недоступен", 
            chat_id=chat_id, 
            message_id=edit_message_id
        )
        return

    try:
        results = sp.search(q=query, limit=limit, offset=offset, type='track')
        tracks = results['tracks']['items']
        total = results['tracks']['total']
    except Exception: 
        
        await bot.edit_message_text(
            text="❌ Ошибка поиска Spotify. Попробуйте позже.", 
            chat_id=chat_id, 
            message_id=edit_message_id
        )
        return

    if not tracks:
        final_text = "❌ Больше ничего не найдено на этой странице." if offset > 0 else "❌ Ничего не найдено в Spotify."
        
        await bot.edit_message_text(text=final_text, chat_id=chat_id, message_id=edit_message_id)
        return

    kb = InlineKeyboardBuilder()
    
    for t in tracks:
        artists = ", ".join(a['name'] for a in t['artists'])
        duration_ms = t['duration_ms']
        minutes = duration_ms // 60000
        seconds = (duration_ms % 60000) // 1000
        duration_str = f"{minutes}:{seconds:02d}" 
        
        info = f"({duration_str}) {artists} - {t['name']}"
        kb.button(text=info, callback_data=TrackCallbackData(track_id=t['id']).pack())

    nav_buttons = []
    
    if offset > 0:
        prev_offset = offset - limit
        prev_data = PaginationCallbackData(query=query, offset=prev_offset, limit=limit, source='spotify').pack()
        nav_buttons.append(types.InlineKeyboardButton(text="⬅️ Назад", callback_data=prev_data))

    if offset + limit < total:
        next_offset = offset + limit
        next_data = PaginationCallbackData(query=query, offset=next_offset, limit=limit, source='spotify').pack()
        nav_buttons.append(types.InlineKeyboardButton(text="Вперед ➡️", callback_data=next_data))

    if nav_buttons:
        kb.row(*nav_buttons)
        
    kb.adjust(1)

    page_info = f"Страница: {offset//limit + 1}/{ (total + limit - 1) // limit }"
    
    await bot.edit_message_text(
        text=f"✅ Найденные треки (Spotify): {page_info}", 
        chat_id=chat_id, 
        message_id=edit_message_id, 
        reply_markup=kb.as_markup()
    )


@dp.callback_query(PaginationCallbackData.filter())
async def navigate_pages(cb: CallbackQuery, callback_data: PaginationCallbackData):
    await cb.answer()
    
    if callback_data.source == 'spotify':
        await perform_spotify_search_and_send(
            chat_id=cb.message.chat.id,
            query=callback_data.query,
            offset=callback_data.offset,
            limit=callback_data.limit,
            edit_message_id=cb.message.message_id
        )
    elif callback_data.source == 'soundcloud':
        await perform_soundcloud_search_and_send(
            chat_id=cb.message.chat.id,
            query=callback_data.query,
            offset=callback_data.offset,
            limit=callback_data.limit,
            edit_message_id=cb.message.message_id
        )

async def perform_soundcloud_search_and_send(chat_id: int, query: str, offset: int, limit: int, edit_message_id: int):
    
    status_text = f"🔍 Поиск SoundCloud: {query}" + (f" (страница {offset//limit + 1})" if offset > 0 else "") + "..."
    await bot.edit_message_text(text=status_text, chat_id=chat_id, message_id=edit_message_id)

    soundcloud_tracks, has_next = await search_soundcloud(query, limit, offset)

    if not soundcloud_tracks:
        final_text = "❌ Больше ничего не найдено на этой странице." if offset > 0 else "❌ Ничего не найдено в SoundCloud."
        await bot.edit_message_text(
            text=final_text, 
            chat_id=chat_id, 
            message_id=edit_message_id
        )
        return

    kb = InlineKeyboardBuilder()
    
    for t in soundcloud_tracks:
        duration_ms = t.get('duration', 0)
        minutes = duration_ms // 60000
        seconds = (duration_ms % 60000) // 1000
        duration_str = f"{minutes}:{seconds:02d}" 
        
        info = f"({duration_str}) {t['title']}"
        kb.button(
            text=info, 
            callback_data=SoundcloudCallbackData(track_id=t['id']).pack()
        )
    
    nav_buttons = []

    if offset > 0:
        prev_offset = offset - limit
        prev_data = PaginationCallbackData(query=query, offset=prev_offset, limit=limit, source='soundcloud').pack()
        nav_buttons.append(types.InlineKeyboardButton(text="⬅️ Назад", callback_data=prev_data))

    if has_next: 
        next_offset = offset + limit
        next_data = PaginationCallbackData(query=query, offset=next_offset, limit=limit, source='soundcloud').pack()
        nav_buttons.append(types.InlineKeyboardButton(text="Вперед ➡️", callback_data=next_data))

    if nav_buttons:
        kb.row(*nav_buttons)

    kb.adjust(1)
    
    page_info = f"Страница: {offset//limit + 1}"
    
    await bot.edit_message_text(
        text=f"✅ Найденные треки (SoundCloud): {page_info}", 
        chat_id=chat_id, 
        message_id=edit_message_id,
        reply_markup=kb.as_markup()
    )
    
@dp.callback_query(SoundcloudCallbackData.filter())
async def dl_soundcloud_track(cb: CallbackQuery, callback_data: SoundcloudCallbackData):
    track_id = callback_data.track_id
    await cb.answer()
    
    try:
        await bot.delete_message(cb.message.chat.id, cb.message.message_id)
    except Exception: 
        pass
    
    track_info = await get_soundcloud_track_info(track_id)
    
    if not track_info or 'permalink_url' not in track_info:
        await bot.send_message(text=f"❌ Не удалось получить данные трека SoundCloud {track_id}.", chat_id=cb.message.chat.id)
        return
        
    track_url = track_info['permalink_url']
    artist = track_info.get('user', {}).get('username', 'Unknown Artist')
    title = track_info.get('title', 'SoundCloud Track')
    query_display = f"{artist} - {title}"
    
    sent_msg = await bot.send_message(
        text=f"🗂️ Скачивание SoundCloud: {query_display}...", 
        chat_id=cb.message.chat.id
    )

    sf_art = sanitize_filename(artist)
    sf_title = sanitize_filename(title)
    fname = f"{sf_art}-{sf_title}.mp3"
    temp_file = None

    ydl_opts = {
        'format': 'bestaudio/best',
        'postprocessors': [{
            'key': 'FFmpegExtractAudio',
            'preferredcodec': 'mp3',
            'preferredquality': '192',
        }],
        'outtmpl': f"{uuid.uuid4()}.%(ext)s",
        'noplaylist': True,
        'keepvideo': True,  
    }

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(track_url, download=True)
            
            temp_fname = ydl.prepare_filename(info)
            
            found = False
            base_fname = os.path.splitext(temp_fname)[0]
            for ext in ['.mp3', '.webm', '.m4a', '.opus', '.ogg']:
                temp = base_fname + ext
                if os.path.exists(temp):
                    temp_file = temp
                    os.rename(temp_file, fname)
                    found = True
                    break
            
            if not found:
                raise FileNotFoundError("No source file found after download and processing.")

        if not os.path.exists(fname):
            raise FileNotFoundError("Audio file not found after processing.")
            
        audio = FSInputFile(fname, filename=f"{artist} - {title}.mp3")
        await bot.send_audio(
            chat_id=cb.from_user.id, 
            audio=audio, 
            caption=f"☁️ {query_display}",
            performer=artist,
            title=title
        )
        await sent_msg.delete()
        
    except Exception as e:
        err = str(e).split('\n')[0]
        await bot.edit_message_text(
            text=f"Не удалось скачать SoundCloud трек: {err}",
            chat_id=sent_msg.chat.id,
            message_id=sent_msg.message_id
        )
        
    finally:
        if os.path.exists(fname):
            try: 
                os.remove(fname)
            except Exception: 
                pass
        if temp_file and os.path.exists(temp_file):
            try: 
                os.remove(temp_file)
            except Exception: 
                pass


@dp.callback_query(TrackCallbackData.filter())
async def dl_track(cb: CallbackQuery, callback_data: TrackCallbackData):
    tid = callback_data.track_id
    await cb.answer()
    
    try:
        await bot.delete_message(cb.message.chat.id, cb.message.message_id)
    except Exception: 
        pass
    
    if not sp:
        await bot.send_message(
            text="Ошибка: поиск музыки недоступен.", 
            chat_id=cb.message.chat.id
        )
        return
        
    try:
        track = sp.track(tid)
        artist = ", ".join(a['name'] for a in track['artists'])
        title = track['name']
        query = f"{artist} - {title}" 
    except Exception: 
        
        await bot.send_message(
            text="Не удалось получить данные трека.", 
            chat_id=cb.message.chat.id
        )
        return
    
    sent_msg = await bot.send_message(
        text=f"🗂️Скачивание: {query}...", 
        chat_id=cb.message.chat.id
    )
    
    sf_art = sanitize_filename(artist)
    sf_title = sanitize_filename(title)
    fname = f"{sf_art}-{sf_title}.mp3"

    ydl_opts = {
        'format': 'bestaudio/best',
        'postprocessors': [{
            'key': 'FFmpegExtractAudio',
            'preferredcodec': 'mp3',
            'preferredquality': '192',
        }],
        'outtmpl': f"{uuid.uuid4()}.%(ext)s",
        'noplaylist': True,
        'keepvideo': True,  
        'default_search': 'ytsearch1',
    }
    
    temp_file = None

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(query, download=True)
            
            temp_fname = ydl.prepare_filename(info)
            
            found = False
            base_fname = os.path.splitext(temp_fname)[0]
            for ext in ['.mp3', '.webm', '.m4a', '.opus', '.ogg']:
                temp = base_fname + ext
                if os.path.exists(temp):
                    temp_file = temp
                    os.rename(temp_file, fname)
                    found = True
                    break
            
            if not found:
                raise FileNotFoundError("No source file found after download and processing.")

        if not os.path.exists(fname):
            raise FileNotFoundError("Audio file not found after processing.")
            
        audio = FSInputFile(fname, filename=f"{artist} - {title}.mp3")
        await bot.send_audio(
            chat_id=cb.from_user.id, 
            audio=audio, 
            caption=f"🎧 {query}",
            performer=artist,
            title=title
        )
        await sent_msg.delete()
        
    except Exception as e:
        err = str(e).split('\n')[0]
        
        await bot.edit_message_text(
            text=f"Не удалось скачать: {err}",
            chat_id=sent_msg.chat.id,
            message_id=sent_msg.message_id
        )
        
    finally:
        if os.path.exists(fname):
            try: 
                os.remove(fname)
            except Exception: 
                pass
        if temp_file and os.path.exists(temp_file):
            try: 
                os.remove(temp_file)
            except Exception: 
                pass

async def main():
    await bot.delete_webhook(drop_pending_updates=True)
    await dp.start_polling(bot)

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass