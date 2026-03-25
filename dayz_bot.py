import discord
from discord.ext import commands, tasks
import a2s
import asyncio
import logging
from typing import Optional, Dict
import json
import os

# Настройка логирования
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

class DayZBot(commands.Bot):
    def __init__(self):
        intents = discord.Intents.default()
        intents.presences = True
        intents.guilds = True
        
        super().__init__(command_prefix='!', intents=intents)
        
        # Загрузка конфигурации
        self.config = self.load_config()
        self.servers_status = {}
        
    def load_config(self):
        """Загрузка конфигурации из файла"""
        config_file = 'config.json'
        
        default_config = {
            'token': 'YOUR_BOT_TOKEN_HERE',
            'servers': [
                {
                    'name': 'DayZ Server 1',
                    'ip': '127.0.0.1',
                    'port': 2302,  # Game port
                    'query_port': 27016  # Steam query port
                },
                {
                    'name': 'DayZ Server 2',
                    'ip': '127.0.0.1',
                    'port': 2303,
                    'query_port': 27017
                }
            ],
            'update_interval': 60,  # seconds
            'status_template': "{name} | {players}/{max_players} | {status}"
        }
        
        if not os.path.exists(config_file):
            with open(config_file, 'w', encoding='utf-8') as f:
                json.dump(default_config, f, indent=4, ensure_ascii=False)
            logger.info(f"Создан файл конфигурации {config_file}. Пожалуйста, отредактируйте его.")
            return default_config
        
        with open(config_file, 'r', encoding='utf-8') as f:
            return json.load(f)
    
    async def query_server(self, server: Dict) -> Optional[Dict]:
        """Запрос информации о сервере DayZ"""
        try:
            # Создаем адрес для запроса
            address = (server['ip'], server['query_port'])
            
            # Запрашиваем информацию о сервере
            info = await asyncio.get_event_loop().run_in_executor(
                None, 
                lambda: a2s.info(address, timeout=5.0)
            )
            
            # Запрашиваем информацию о игроках
            players = await asyncio.get_event_loop().run_in_executor(
                None,
                lambda: a2s.players(address, timeout=5.0)
            )
            
            return {
                'name': server['name'],
                'server_name': info.server_name,
                'map': info.map_name,
                'players': info.player_count,
                'max_players': info.max_players,
                'ping': info.ping,
                'players_list': [p.name for p in players],
                'online': True
            }
            
        except Exception as e:
            logger.error(f"Ошибка при запросе сервера {server['name']}: {e}")
            return {
                'name': server['name'],
                'online': False,
                'error': str(e)
            }
    
    async def update_status(self):
        """Обновление статуса бота"""
        status_texts = []
        
        for server in self.config['servers']:
            status = await self.query_server(server)
            self.servers_status[server['name']] = status
            
            if status['online']:
                status_text = self.config['status_template'].format(
                    name=server['name'],
                    players=status['players'],
                    max_players=status['max_players'],
                    map=status['map'],
                    status="🟢 ONLINE"
                )
                status_texts.append(status_text)
            else:
                status_text = self.config['status_template'].format(
                    name=server['name'],
                    players=0,
                    max_players=0,
                    map="N/A",
                    status="🔴 OFFLINE"
                )
                status_texts.append(status_text)
        
        # Обновляем статус бота
        if status_texts:
            # Объединяем все сервера в один статус
            combined_status = " | ".join(status_texts)
            
            # Ограничиваем длину статуса (Discord ограничение ~128 символов)
            if len(combined_status) > 128:
                combined_status = combined_status[:125] + "..."
            
            await self.change_presence(
                activity=discord.Game(name=combined_status)
            )
    
    @tasks.loop(seconds=60)
    async def update_status_loop(self):
        """Цикл обновления статуса"""
        await self.update_status()
    
    @update_status_loop.before_loop
    async def before_update_status(self):
        """Ожидание готовности бота перед запуском цикла"""
        await self.wait_until_ready()
    
    async def setup_hook(self):
        """Настройка бота при запуске"""
        # Запускаем цикл обновления статуса
        interval = self.config.get('update_interval', 60)
        self.update_status_loop.change_interval(seconds=interval)
        self.update_status_loop.start()
        
        # Обновляем статус сразу при запуске
        await self.update_status()
    
    async def on_ready(self):
        """Событие при готовности бота"""
        logger.info(f'Бот {self.user} успешно запущен!')
        logger.info(f'Отслеживается серверов: {len(self.config["servers"])}')
        
        # Выводим информацию о серверах в консоль
        for server in self.config['servers']:
            logger.info(f"Сервер: {server['name']} - {server['ip']}:{server['query_port']}")

# Команды для управления ботом
@bot.command(name='servers')
async def show_servers(ctx):
    """Показать статус всех серверов"""
    embed = discord.Embed(
        title="📊 Статус DayZ серверов",
        color=discord.Color.blue()
    )
    
    for server_name, status in bot.servers_status.items():
        if status['online']:
            value = f"**Игроков:** {status['players']}/{status['max_players']}\n"
            value += f"**Карта:** {status['map']}\n"
            value += f"**Пинг:** {status['ping']}ms\n"
            
            if status['players_list']:
                players_preview = ", ".join(status['players_list'][:5])
                if len(status['players_list']) > 5:
                    players_preview += f" и еще {len(status['players_list']) - 5}"
                value += f"**Игроки:** {players_preview}"
            
            embed.add_field(
                name=f"🟢 {server_name}",
                value=value,
                inline=False
            )
        else:
            embed.add_field(
                name=f"🔴 {server_name}",
                value=f"**Статус:** Оффлайн\n**Ошибка:** {status.get('error', 'Неизвестная ошибка')}",
                inline=False
            )
    
    await ctx.send(embed=embed)

@bot.command(name='refresh')
async def refresh_servers(ctx):
    """Принудительно обновить статус серверов"""
    await ctx.send("🔄 Обновляю статус серверов...")
    await bot.update_status()
    await ctx.send("✅ Статус обновлен!")

@bot.command(name='add_server')
@commands.has_permissions(administrator=True)
async def add_server(ctx, name: str, ip: str, game_port: int, query_port: int):
    """Добавить новый сервер (только для администраторов)"""
    new_server = {
        'name': name,
        'ip': ip,
        'port': game_port,
        'query_port': query_port
    }
    
    bot.config['servers'].append(new_server)
    
    # Сохраняем в файл
    with open('config.json', 'w', encoding='utf-8') as f:
        json.dump(bot.config, f, indent=4, ensure_ascii=False)
    
    await ctx.send(f"✅ Сервер {name} успешно добавлен!")

@bot.command(name='remove_server')
@commands.has_permissions(administrator=True)
async def remove_server(ctx, name: str):
    """Удалить сервер (только для администраторов)"""
    servers = [s for s in bot.config['servers'] if s['name'] != name]
    
    if len(servers) == len(bot.config['servers']):
        await ctx.send(f"❌ Сервер с именем {name} не найден!")
        return
    
    bot.config['servers'] = servers
    
    # Сохраняем в файл
    with open('config.json', 'w', encoding='utf-8') as f:
        json.dump(bot.config, f, indent=4, ensure_ascii=False)
    
    await ctx.send(f"✅ Сервер {name} успешно удален!")

# Создаем экземпляр бота
bot = DayZBot()

# Запуск бота
if __name__ == "__main__":
    if bot.config['token'] == 'YOUR_BOT_TOKEN_HERE':
        logger.error("Пожалуйста, укажите токен бота в файле config.json!")
    else:
        bot.run(bot.config['token'])