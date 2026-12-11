import re
import aiohttp
from discord.ext import commands
from discord import TextChannel

class Prihlasky(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.init_role_name = 'Navsteva'
        self.member_role_name = 'Member'
        self.forever_role_name = 'Forever'
        self.retail_role_name = 'Retail'

    @commands.Cog.listener()
    async def on_member_join(self, member):
        init_role = self.bot.get_role(member.guild, self.init_role_name)
        if (init_role is not None):
            await member.add_roles(init_role)

    @staticmethod
    def try_get_char(texts):
        regexes = [
            r'https://raider.io/characters/eu/[\w\'\-]+/(\w+)\??',
            r'https://worldofwarcraft.com/en-gb/character/eu/[\w\-\']+/(\w+)',
            r'https://worldofwarcraft.blizzard.com/en-gb/character/eu/[\w\-\']+/(\w+)',
            r'[nN]ick\s*:\s*([\w]*)(?:-[\w\' \-]*)?',
            r'[Nn]ick / Jméno postavy \(+server\): (.*)(?:\s?[\+\-]\s?[\w\' \-\d]*)',
            r'Jm[ée]no postavy\s*:\s*([\w]*)(?:-[\w\' \-\d]*)?'
        ]
        for text in texts:
            for r in regexes:
                nick = re.findall(r, text)
                if nick is not None and len(nick) != 0:
                    return nick[0]

        return None

    @commands.Cog.listener()
    async def on_message(self, message):
        if message.author.id == self.bot.user.id: #filter out own messages
            return
        if not hasattr(message.channel, 'name') or message.channel.name != 'prihlaska-prazdna':
            return
        test_texts = []
        for e in message.embeds:
            test_texts.append(str(e.url))
        test_texts.append(message.content)

        nick = self.try_get_char(test_texts)
        print (nick)
        if nick is None:
            nickname = 'null'
        else:
            nickname = nick

        print (nickname)
        await message.channel.edit(name='prihlaska-' + nickname)
        await message.channel.category.create_text_channel("prihlaska-prazdna")

    async def fix_full_archiv(self, category):
        if len(category.channels) >= 50:
            await category.edit(name = 'archiv-prihlasek-' + str(category.id))
            await category.clone(name = 'archiv-prihlasek')
            dw = self.bot.get_cog('Download')
            await dw.backup_category(category)

    async def backup_channel(self, channel):
        #TODO add check for S3 connection
        dw = self.bot.get_cog('Download')
        await dw.backup_channel(channel)

    async def upload_to_prihlasky(self, channel):
        if not self.bot.prihlasky_secret:
            raise GuildApplicationException("no bot.prihlasky_secret defined, unable to upload")
        if not self.bot.prihlasky_url:
            raise GuildApplicationException("no bot.prihlasky_url defined, unable to upload")
        dw = self.bot.get_cog('Download')
        content = await dw.dw_channel_bytes(channel)
        async with aiohttp.ClientSession() as session:
            async with session.post(
                url=self.bot.prihlasky_url + '/upload',
                data=content,
                headers={
                    'Content-Type': 'application/octet-stream',
                    'token': self.bot.prihlasky_secret
                }
            ) as response:
                if response.status != 204:
                    await self.bot.send_to_admin(str(response.status))

    @commands.has_any_role('Personalni oddeleni (HR)', 'Guild Officir', 'Admin')
    @commands.command()
    async def archiv(self, ctx):
        await self._archive_application(ctx)

    async def _archive_application(self, ctx):
        channel = ctx.channel
        if channel.name.startswith('prihlaska-'):
            for category in ctx.guild.categories:
                if (category.name == 'archiv-prihlasek'):
                    await channel.move(beginning=True, category=category, sync_permissions=True)
                    await self.fix_full_archiv(category)
                    try:
                        await self.backup_channel(channel)
                    except Exception as e:
                        await self.bot.send_error_to_admin(f"backup failed for {channel.name}", e)
                    try:
                        await self.upload_to_prihlasky(channel)
                    except Exception as e:
                        await self.bot.send_error_to_admin(f"upload failed for {channel.name}", e)
                    break

    @commands.has_any_role('Personalni oddeleni (HR)', 'Guild Officir', 'Admin')
    @commands.command()
    async def inv_r(self, ctx):
        await self._invite(ctx, self.retail_role_name)

    @commands.has_any_role('Personalni oddeleni (HR)', 'Guild Officir', 'Admin')
    @commands.command()
    async def inv_f(self, ctx):
        await self._invite(ctx, self.forever_role_name)

    @commands.has_any_role('Personalni oddeleni (HR)', 'Guild Officir', 'Admin')
    @commands.command()
    async def inv(self, ctx):
        await self._invite(ctx)

    async def _get_applicant(self, ctx):
        channel = ctx.channel
        if ctx.guild is None or not isinstance(channel, TextChannel):
            raise GuildApplicationException("Invitation requires an application text channel")
        prefix = 'prihlaska-'
        if not channel.name.startswith(prefix):
            raise GuildApplicationException("Invitation requires an application channel")
        nickname = channel.name[len(prefix):]
        if nickname in ('', 'prazdna', 'null'):
            raise GuildApplicationException("Application has no character name")

        first = None
        async for message in channel.history(limit=1, oldest_first=True):
            first = message
            break
        if first is None:
            raise GuildApplicationException("Application channel is empty")
        author = first.author
        member = ctx.guild.get_member(author.id)
        if member is None:
            raise GuildApplicationException("Applicant is not available in the server member cache")
        if member.bot:
            raise GuildApplicationException("The first application message belongs to a bot")
        return member, nickname.title()

    async def _invite(self, ctx, version_role_name=None):
        member, nickname = await self._get_applicant(ctx)
        role_names = [self.init_role_name, self.member_role_name]
        if version_role_name is not None:
            role_names.append(version_role_name)
        roles = []
        for name in role_names:
            role = self.bot.get_role(ctx.guild, name)
            if role is None:
                raise GuildApplicationException(f"Couldn't identify role: {name}")
            roles.append(role)

        init_role, *roles_to_add = roles
        await member.add_roles(*roles_to_add, reason="invited")
        if member.get_role(init_role.id) is not None:
            await member.remove_roles(init_role, reason="invited")
        await member.edit(nick=nickname)
        await self._archive_application(ctx)

class GuildApplicationException(Exception):
    def __init__(self,message):
        super().__init__(message)
