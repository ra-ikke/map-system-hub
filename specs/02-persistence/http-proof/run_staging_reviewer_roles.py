"""Read-only probe of a configured reviewer's current role in a Discord test guild."""

import argparse
import asyncio
import json
import os
from pathlib import Path
import sys

if __name__ == "__main__":
    here = Path(__file__).resolve().parent
    sys.path[:0] = [str(here), str(here.parents[2] / ".phase01-runtime" / "discordpy")]

import discord

from review_access import ReviewAccessDenied, ReviewAuthorizer, Reviewer, positive_id


async def check_roles(args, token):
    async with discord.Client(intents=discord.Intents.none()) as client:
        await client.login(token)
        if client.user is None or client.user.id != args.bot_id:
            raise ValueError("A credencial não pertence ao bot de teste selecionado.")
        guild = await client.fetch_guild(args.test_guild_id)
        roles = await guild.fetch_roles()
        if args.reviewer_role_id == guild.id or not any(role.id == args.reviewer_role_id for role in roles):
            raise ValueError("O ID deve identificar um cargo explícito desse servidor de teste.")

        async def fixture_identity(probe_token):
            # The operator-selected member is used only to exercise the role lookup.
            return Reviewer(args.member_id, guild.id) if probe_token == "staging-role-probe" else None

        async def fetch_role_ids(guild_id, user_id):
            if guild_id != guild.id:
                return None
            try:
                member = await guild.fetch_member(user_id)
            except discord.NotFound:
                return None
            except discord.HTTPException as error:
                raise OSError("Não foi possível consultar a associação ao servidor.") from error
            return {role.id for role in member.roles}

        authorizer = ReviewAuthorizer(guild_id=guild.id, allowed_role_ids={args.reviewer_role_id},
                                      resolve_token=fixture_identity, fetch_role_ids=fetch_role_ids)
        for index in range(args.samples):
            result = {"sample": index + 1, "authorized": False}
            try:
                await authorizer.authorize("staging-role-probe", args.member_id)
                result["authorized"] = True
            except ReviewAccessDenied as denied:
                result["reason"] = denied.code
            print(json.dumps(result), flush=True)
            if index + 1 < args.samples:
                await asyncio.sleep(args.interval)


def prompt_id(parser, value, field):
    if value is None:
        try:
            value = input(f"Cole apenas o ID {field} e pressione Enter: ").strip()
        except EOFError:
            parser.error(f"ID {field} não informado.")
    parsed = positive_id(value, 2**64 - 1)
    if parsed is None:
        parser.error(f"O ID {field} deve conter apenas os dígitos copiados do Discord.")
    return parsed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("test-guild-id", "bot-id"):
        parser.add_argument("--" + name, required=True, type=int)
    parser.add_argument("--member-id", help="Discord user ID. Omit to prompt.")
    parser.add_argument("--reviewer-role-id", help="Discord reviewer role ID. Omit to prompt.")
    parser.add_argument("--samples", default=2, type=int)
    parser.add_argument("--interval", default=45, type=int)
    args = parser.parse_args()
    if args.samples < 1 or args.interval < 0:
        parser.error("Informe pelo menos uma amostra e um intervalo não negativo.")
    token = os.environ.get("MAP_HUB_STAGING_DISCORD_TOKEN")
    if not token:
        parser.error("MAP_HUB_STAGING_DISCORD_TOKEN é obrigatório para o bot de teste.")
    args.member_id = prompt_id(parser, args.member_id, "da sua conta")
    args.reviewer_role_id = prompt_id(parser, args.reviewer_role_id, "do cargo de teste")
    try:
        asyncio.run(check_roles(args, token))
    except ValueError as error:
        parser.exit(1, f"{error}\n")
    except (discord.DiscordException, OSError) as error:
        status = f" (HTTP {error.status})" if isinstance(error, discord.HTTPException) else ""
        parser.exit(1, f"Consulta de cargos falhou: {type(error).__name__}{status}\n")


if __name__ == "__main__":
    main()
