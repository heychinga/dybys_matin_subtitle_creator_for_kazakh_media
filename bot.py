import os
import subprocess
import telebot
import imageio_ffmpeg
from dotenv import load_dotenv
from openai import OpenAI

# .env файлынан құпия кілттерді жүктейміз
load_dotenv()
FFMPEG_EXE = imageio_ffmpeg.get_ffmpeg_exe()
BOT_TOKEN = os.getenv("BOT_TOKEN")
GROQ_API_KEY = os.getenv("GROQ_API_KEY")

# Telegram бот пен Groq API клиентін баптаймыз
bot = telebot.TeleBot(BOT_TOKEN)
client = OpenAI(
    base_url="https://api.groq.com/openai/v1",
    api_key=GROQ_API_KEY
)

# Секундтарды SRT субтитр форматындағы уақытқа (сағат:минут:секунд,миллисекунд) айналдыру
def format_timestamp(seconds: float) -> str:
    hours = int(seconds // 3600)
    minutes = int((seconds % 3600) // 60)
    secs = int(seconds % 60)
    millis = int(round((seconds - int(seconds)) * 1000))
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{millis:03d}"

# Whisper сегменттерін дайын SRT мәтініне біріктіру
def segments_to_srt(segments) -> str:
    srt_lines = []
    for i, seg in enumerate(segments, start=1):
        start = format_timestamp(seg["start"] if isinstance(seg, dict) else seg.start)
        end = format_timestamp(seg["end"] if isinstance(seg, dict) else seg.end)
        text = (seg["text"] if isinstance(seg, dict) else seg.text).strip()
        srt_lines.append(f"{i}\n{start} --> {end}\n{text}\n")
    return "\n".join(srt_lines)

# /start командасын өңдеу
@bot.message_handler(commands=['start'])
def cmd_start(message):
    bot.reply_to(
        message,
        "Сәлем! Маған қазақ тіліндегі бейнежазбаны (20 МБ-қа дейін) жібер, "
        "мен оған арналған субтитр файлын (.srt) дайындап беремін."
    )

# Видео хабарламаларды қабылдау және өңдеу
@bot.message_handler(content_types=['video'])
def handle_video(message):
    status_msg = bot.reply_to(message, "⏳ Видео жүктелуде және дыбыс жолы бөлініп алынуда...")

    file_id = message.video.file_id
    video_path = f"{file_id}.mp4"
    audio_path = f"{file_id}.mp3"
    srt_path = f"{file_id}.srt"

    try:
        # Telegram серверінен видеоны жүктеп аламыз
        file_info = bot.get_file(file_id)
        downloaded_file = bot.download_file(file_info.file_path)
        with open(video_path, "wb") as f:
            f.write(downloaded_file)

        # FFmpeg арқылы видеодан аудионы қиып аламыз
        subprocess.run(
            [FFMPEG_EXE, "-i", video_path, "-vn", "-acodec", "libmp3lame", "-q:a", "4", audio_path, "-y"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL
        )

        bot.edit_message_text("🧠 Қазақ тіліндегі сөйлеу тілі танылуда...", message.chat.id, status_msg.message_id)

        # Аудионы Groq Whisper нейрожелісіне жібереміз
        with open(audio_path, "rb") as audio_file:
            transcription = client.audio.transcriptions.create(
                file=(audio_path, audio_file.read()),
                model="whisper-large-v3",
                language="kk",
                response_format="verbose_json",
                temperature=0.0
            )

        # Нәтижені SRT форматына айналдырып, файлға сақтаймыз
        srt_content = segments_to_srt(transcription.segments)

        with open(srt_path, "w", encoding="utf-8") as srt_file:
            srt_file.write(srt_content)

        # Дайын .srt файлды пайдаланушыға жібереміз
        with open(srt_path, "rb") as srt_file:
            bot.send_document(
                message.chat.id,
                srt_file,
                visible_file_name="subtitles_kk.srt",
                caption="✅ Дайын! Міне, қазақ тіліндегі субтитрлер файлы."
            )
        bot.delete_message(message.chat.id, status_msg.message_id)

    except Exception as e:
        bot.edit_message_text(f"❌ Қате орын алды: {e}", message.chat.id, status_msg.message_id)

    finally:
        # Уақытша файлдарды компьютерден өшіреміз
        for path in [video_path, audio_path, srt_path]:
            if os.path.exists(path):
                os.remove(path)

print("Бот іске қосылды!")
bot.infinity_polling(timeout=20, long_polling_timeout=10)
