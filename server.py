"""Single-profile, local-only client. Closing a tab never sends a game input."""

import argparse
import json
import os
import secrets
import shutil
import subprocess
import sys
import threading
import traceback
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import predictors
from adventure import PROFILE, Adventure
from nhtty import ROLES
from practice import Practice

WEB = Path(__file__).resolve().parent / "web"
HOST = "127.0.0.1"
DEFAULT_PORT = 18767
STATIC = {
    "/": ("index.html", "text/html"),
    "/game.js": ("game.js", "application/javascript"),
    "/practice.js": ("practice.js", "application/javascript"),
    "/game.css": ("game.css", "text/css"),
}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, payload, code=200, mime="application/json"):
        if isinstance(payload, dict):
            payload = json.dumps(payload, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; frame-ancestors 'none'; style-src 'self' 'unsafe-inline'; base-uri 'none'; object-src 'none'",
        )
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(payload)

    def local(self):
        return self.headers.get("Host") == self.server.address and self.headers.get(
            "Sec-Fetch-Site", "none"
        ) in ("same-origin", "none")

    def do_GET(self):
        if not self.local():
            return self.reply({}, 403)
        if self.path in STATIC:
            filename, mime = STATIC[self.path]
            return self.reply((WEB / filename).read_bytes(), mime=mime)
        if self.path == "/health":
            return self.reply({"application": "nh-cn-v1"})
        if self.path == "/state":
            with self.server.lock:
                return self.reply({**self.server.game.state(), "token": self.server.token})
        if self.path == "/favicon.ico":
            return self.reply(b"", 204)
        self.reply({}, 404)

    def do_POST(self):
        s = self.server
        if (
            not self.local()
            or self.path
            not in {
                "/act",
                "/preview",
                "/review",
                "/timing",
                "/export",
                "/practice",
                "/practice/try",
                "/practice/save",
                "/forget",
            }
            or self.headers.get("Origin") != "http://" + s.address
            or self.headers.get("X-Game-Token") != s.token
            or self.headers.get("Content-Type") != "application/json"
        ):
            return self.reply({}, 403)
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 4096:
                raise ValueError()
            data = json.loads(self.rfile.read(length))
            if not isinstance(data, dict):
                raise ValueError()
        except (ValueError, RecursionError):
            return self.reply({"error": "请求格式不正确。"}, 400)
        with s.lock:
            game = s.game
            try:
                if self.path == "/export":
                    return self.reply(game.study.export(), mime="application/x-ndjson")
                if self.path == "/practice":
                    return self.reply(s.practice.directory())
                if self.path == "/practice/try":
                    model = game.adviser.model if game.adviser else None
                    return self.reply(s.practice.attempt(data.get("card"), data.get("text"), model))
                if self.path == "/practice/save":
                    return self.reply(s.practice.save(data.get("id"), data.get("rewrite")))
                if self.path == "/forget":
                    event_id = data.get("id")
                    game.study.forget(event_id)
                    for event in game.events:
                        if event["id"] == event_id:
                            event.update(label=None, rewrite=None)
                    return self.reply({"id": event_id})
                if self.path == "/review":
                    if "label" not in data:
                        raise ValueError("需要提供标注。")
                    return self.reply(
                        game.study.review(game.sample(data.get("id")), data["label"], data.get("rewrite"))
                    )
                if self.path == "/timing":
                    return self.reply(
                        game.study.client_time(game.sample(data.get("id")), data.get("client_ms"))
                    )
                text = data.get("text")
                kind = data.get("kind", "say")
                typed = data.get("typed", False)
                only = data.get("review_only", False)
                if (
                    not isinstance(text, str)
                    or len(text) > 160
                    or kind not in ("say", "key", "resume", "sync")
                    or type(typed) is not bool
                    or type(only) is not bool
                ):
                    raise ValueError("指令格式不正确。")
                if data.get("revision") != game.revision:
                    return self.reply(game.state(), 409)
                if self.path == "/preview":
                    return self.reply(game.preview(text))
                state = game.act(
                    text,
                    kind,
                    typed=typed,
                    preview_id=data.get("preview_id"),
                    review_only=only,
                )
            except ValueError as e:
                return self.reply({"error": str(e)}, 400)
            except Exception:
                traceback.print_exc()
                if self.path == "/act":
                    game.revision = secrets.token_hex(8)
                return self.reply({"error": "本地服务没有正常返回，请刷新并核对画面。"}, 500)
            return self.reply(state)


def show(url):
    if sys.platform == "darwin":
        cmd = ["open"]
        if Path("/Applications/Google Chrome.app").exists():
            cmd.extend(["-a", "Google Chrome"])
        subprocess.run([*cmd, url], check=True)
    else:
        import webbrowser

        webbrowser.open(url)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--port", type=int, default=DEFAULT_PORT)
    p.add_argument("--profile", type=Path, default=PROFILE)
    p.add_argument("--role", choices=tuple(ROLES), default="valkyrie", help="Starting role for a new game")
    p.add_argument("--no-ai", action="store_true")
    p.add_argument(
        "--review-context", action="store_true", help="Review single requests after a description"
    )
    p.add_argument("--dialogue", action="store_true", help="Allow reviewed edits and inventory references")
    p.add_argument("--reserves", action="store_true", help="Keep an explicit amount and move the rest")
    p.add_argument("--ground-pickups", action="store_true", help="Review one named stack on the current tile")
    p.add_argument("--light-meals", action="store_true", help="Classify requests for one carried food locally")
    p.add_argument("--light-doors", action="store_true", help="Score single door requests with the local character classifier")
    p.add_argument("--key-help", action="store_true", help="Explain stock tty bindings without sending game keys")
    guides = p.add_mutually_exclusive_group()
    guides.add_argument("--context-guide", action="store_true", help="Separate a scene from the question in local how-to help (includes --key-help)")
    guides.add_argument("--dual-guide", action="store_true", help="Try the two-score local how-to classifier (includes --key-help)")
    guides.add_argument("--light-guide", action="store_true", help="Try local how-to guidance (includes --key-help)")
    p.add_argument("--door-review", action="store_true", help="Verify a single adjacent door before asking for consent")
    p.add_argument("--meal-list", action="store_true", help="Choose a numbered food and recheck the list on approval")
    p.add_argument("--meal-review", action="store_true", help="Review carried food separately from floor food")
    p.add_argument("--ground-roles", action="store_true", help="Check paired amounts in a pending pickup edit")
    p.add_argument("--light-ground-roles", action="store_true", help="Locally classify quantity roles after explicit checks")
    p.add_argument("--reuse-floor", action="store_true", help="Reuse a displayed floor list once, before confirmation only")
    p.add_argument("--ground-followups", action="store_true", help="Use the last floor list and revise one proposed quantity")
    p.add_argument("--light-ground-edits", action="store_true", help="Classify uncertain pickup quantity edits locally")
    p.add_argument("--light-pickups", action="store_true", help="Score uncertain floor requests locally")
    p.add_argument("--route-steps", action="store_true", help="Offer one reviewed step on the last route")
    p.add_argument("--light-steps", action="store_true", help="Use a local character classifier for step requests")
    p.add_argument("--routes", action="store_true", help="Preview a path on the current map without moving")
    p.add_argument("--check-routes", action="store_true", help="Screen broader path requests with mini14")
    p.add_argument("--locates", action="store_true", help="Show matching map symbols without sending keys")
    p.add_argument("--check-locates", action="store_true", help="Screen broader location requests with mini13")
    p.add_argument("--glances", action="store_true", help="Inspect a visible map cell in vanilla NetHack")
    p.add_argument("--revisions", action="store_true", help="Revise a pending transfer by a count or delta")
    p.add_argument("--micro-edits", action="store_true", help="Test the optional local edit classifier")
    p.add_argument("--portions", action="store_true", help="Counted sack transfers with confirmation")
    p.add_argument("--practice", action="store_true", help="Open the optional practice dialog")
    p.add_argument("--model", choices=(*predictors.NAMES, "light"), default="qwen")
    p.add_argument("--fast-tty", action="store_true")
    p.add_argument("--recount", action="store_true", help="Allow one count question after a verified transfer (includes --stock-counts)")
    p.add_argument("--stock-take", action="store_true", help="Propose taking one counted stack from a named source")
    p.add_argument("--light-stock", action="store_true", help="Recognize extra read-only stock questions with a local character classifier")
    p.add_argument("--stock-counts", action="store_true", help="Read counts for carried items, sack contents and the ground separately")
    p.add_argument("--pack-counts", action="store_true", help="Count a named item in the current inventory")
    p.add_argument("--arrival-gold", action="store_true", help="Accept a quantity request immediately after a gold walk")
    p.add_argument("--collect-gold", action="store_true", help="Offer a separate gold pickup after walking to a named pile")
    p.add_argument("--gold-choice", action="store_true", help="Choose a pile by direction or displayed number before proposing a walk")
    p.add_argument("--avoid-retrace", action="store_true", help="Avoid previous cells when resuming a walk")
    p.add_argument("--pet-wait", action="store_true", help="Offer a separately confirmed one-turn wait before replanning")
    p.add_argument("--resume-walk", action="store_true", help="Remember an interrupted destination until the next request")
    p.add_argument("--spoken-targets", action="store_true", help="Recognize a walk onto visible stairs or gold without changing floors or collecting")
    p.add_argument("--letter-edits", action="store_true", help="Revise occupied inventory letters before confirming")
    p.add_argument("--pack-goals", action="store_true", help="Top up carried food from a pile on this square")
    p.add_argument("--light-pack-goals", action="store_true", help="Recognize conversational pickup totals")
    p.add_argument("--direct-goals", action="store_true", help="Start a transfer by specifying a final destination total")
    p.add_argument("--tuned-requests", action="store_true", help="Use the standalone MiniLM branch for destination totals")
    p.add_argument("--stock-goals", action="store_true", help="Revise a pending transfer to reach a destination total")
    p.add_argument("--tuned-goals", action="store_true", help="Use MiniLM for conversational destination totals")
    p.add_argument("--transfer-previews", action="store_true", help="Show totals before and after a pending transfer")
    p.add_argument("--tuned-previews", action="store_true", help="Classify conversational stock previews with mini14")
    p.add_argument("--paired-edits", action="store_true", help="Correct two amounts against a pending stack transfer")
    p.add_argument("--tuned-pairs", action="store_true", help="Classify conversational retractions with the mini14 encoder")
    p.add_argument("--tuned-settings", action="store_true", help="Use the local MiniLM pickup classifier with mini14")
    p.add_argument("--pickup-settings", action="store_true", help="Check and confirm automatic pickup settings")
    p.add_argument("--gear-dialogue", action="store_true", help="Review inventory letter changes and follow up on armor")
    p.add_argument("--spoken-commands", action="store_true", help="Bind explicit arguments in conversational opening commands")
    p.add_argument("--light-approach", action="store_true", help="Score spoken walks to enabled destinations")
    p.add_argument("--door-walk", action="store_true", help="Approach one verified closed door without opening it")
    p.add_argument("--gold-walk", action="store_true", help="Propose a watched walk onto visible gold without picking it up")
    p.add_argument("--stair-walk", action="store_true", help="Draw and propose a watched route to unique visible stairs")
    p.add_argument("--spoken-walk", action="store_true", help="Allow conversational revisions to a pending walk")
    p.add_argument("--walk-edits", action="store_true", help="Edit the number of steps before confirming a watched walk")
    p.add_argument("--watch-turns", action="store_true", help="Confirm bounded searches and waits with a visible creature stop condition")
    p.add_argument("--open", action="store_true")
    args = p.parse_args()
    if args.tuned_pairs and (not args.paired_edits or args.no_ai or args.model != "mini14"):
        p.error("--tuned-pairs requires --paired-edits and --model mini14 with AI enabled")
    if args.tuned_requests and (not args.direct_goals or args.no_ai or args.model != "mini14"):
        p.error("--tuned-requests requires --direct-goals and --model mini14 with AI enabled")
    if args.direct_goals:
        args.stock_goals = True
    if args.tuned_goals and (not args.stock_goals or args.no_ai or args.model != "mini14"):
        p.error("--tuned-goals requires --stock-goals and --model mini14 with AI enabled")
    if args.stock_goals:
        args.transfer_previews = True
    if args.tuned_previews and (not args.transfer_previews or args.no_ai or args.model != "mini14"):
        p.error("--tuned-previews requires --transfer-previews and --model mini14 with AI enabled")
    if args.paired_edits or args.transfer_previews:
        args.revisions = True
    if args.tuned_settings and (not args.pickup_settings or args.no_ai or args.model != "mini14"):
        p.error("--tuned-settings requires --pickup-settings and --model mini14 with AI enabled")
    if args.recount:
        args.stock_counts = True
    if args.stock_take:
        args.stock_counts = args.ground_followups = args.portions = True
    if args.door_walk and not (args.route_steps and args.watch_turns and args.door_review):
        p.error("--door-walk requires --route-steps, --watch-turns and --door-review")
    if args.avoid_retrace and not args.resume_walk:
        p.error("--avoid-retrace requires --resume-walk")
    if args.pet_wait and not args.resume_walk:
        p.error("--pet-wait requires --resume-walk")
    if args.resume_walk and not (args.watch_turns and args.route_steps):
        p.error("--resume-walk requires --watch-turns and --route-steps")
    if args.spoken_targets and not (args.gold_walk or args.stair_walk):
        p.error("--spoken-targets requires --gold-walk or --stair-walk")
    if args.gold_choice and not args.gold_walk:
        p.error("--gold-choice requires --gold-walk")
    if args.gold_walk and not (args.route_steps and args.watch_turns):
        p.error("--gold-walk requires --route-steps and --watch-turns")
    if args.stair_walk and not (args.route_steps and args.watch_turns):
        p.error("--stair-walk requires --route-steps and --watch-turns")
    if args.spoken_walk and not args.walk_edits:
        p.error("--spoken-walk requires --walk-edits")
    if args.walk_edits and not (args.route_steps and args.watch_turns):
        p.error("--walk-edits requires --route-steps and --watch-turns")
    if args.meal_list:
        args.meal_review = True
    meal_filter = None
    door_filter = None
    approach_filter = None
    if args.light_approach:
        if args.no_ai or not (args.door_walk or args.spoken_targets):
            p.error("--light-approach requires --door-walk or --spoken-targets and cannot be used with --no-ai")
        from experiments.round48.head import guarded

        try:
            approach_filter = guarded()
        except (OSError, ValueError, KeyError, TypeError) as error:
            p.error(f"Invalid or missing approach classifier ({error}). See experiments/round48/README.md")
    stock_filter = None
    if args.light_stock:
        if args.no_ai or not args.stock_counts:
            p.error("--light-stock requires --stock-counts or --stock-take and cannot be used with --no-ai")
        from experiments.round45.contrast import MORE

        try:
            stock_filter = MORE.load_light()
        except (OSError, ValueError, KeyError, TypeError) as error:
            p.error(f"Invalid or missing count classifier ({error}). See experiments/round45/README.md")
    guide = None
    if args.dual_guide or args.context_guide:
        version = "round29" if args.context_guide else "round28"
        if args.no_ai:
            p.error("The local guide needs a classifier. Use --model light to run it alone.")
        try:
            if args.context_guide:
                from experiments.round29.positions import load as load_context_guide

                guide = load_context_guide()
            else:
                from experiments.round28.model import load as load_guide

                guide = load_guide(mode="checked")
        except (FileNotFoundError, ValueError, KeyError, TypeError) as exc:
            p.error(f"Invalid or missing guide model ({exc}). See experiments/{version}/README.md")
    elif args.light_guide:
        if args.no_ai:
            p.error("--light-guide needs a classifier. Use --model light to run it alone.")
        import howto
        from experiments.round27.head import load

        try:
            guide = howto.consensus(load("contrast"))
        except FileNotFoundError:
            p.error("Missing local guide model. See experiments/round27/README.md")
    if args.light_doors:
        if args.no_ai or not args.door_review:
            p.error("--light-doors requires --door-review and cannot be used with --no-ai")
        from experiments.round24.head import load_light

        door_filter = load_light()
    if args.light_meals:
        if args.no_ai or not args.meal_review:
            p.error("--light-meals requires --meal-review and cannot be used with --no-ai")
        from experiments.round21.head import load_light

        meal_filter = load_light()
    ground_edit_filter = None
    ground_slot_filter = None
    if args.light_ground_roles:
        if args.no_ai or not args.ground_roles:
            p.error("--light-ground-roles requires --ground-roles and cannot be used with --no-ai")
        from experiments.round19.slots import load_light

        ground_slot_filter = load_light()
    pack_goal_filter = None
    if args.light_pack_goals:
        if args.no_ai or not args.pack_goals:
            p.error("--light-pack-goals requires --pack-goals and cannot be used with --no-ai")
        from pack_topup import light

        pack_goal_filter = light(Path(__file__).resolve().parent / ".local/round62/model/light.json")
    if args.reuse_floor or args.ground_roles or args.pack_goals:
        args.ground_followups = True
    if args.ground_followups:
        args.ground_pickups = True
    if args.arrival_gold and not args.collect_gold:
        p.error("--arrival-gold requires --collect-gold")
    if args.collect_gold and not (args.gold_walk and args.ground_pickups):
        p.error("--collect-gold requires --gold-walk and --ground-pickups")
    if args.light_ground_edits:
        if args.no_ai or not args.ground_followups:
            p.error("--light-ground-edits requires --ground-followups and cannot be used with --no-ai")
        from experiments.round17.head import load_light

        ground_edit_filter = load_light()
    pickup_filter = None
    if args.light_pickups:
        if args.no_ai or not args.ground_pickups:
            p.error("--light-pickups requires --ground-pickups and cannot be used with --no-ai")
        from experiments.round16.head import load_light

        pickup_filter = load_light()
    step_filter = None
    if args.light_steps:
        if args.no_ai or not args.route_steps or args.model == "mini15":
            p.error("--light-steps needs --route-steps and cannot be combined with --no-ai or mini15")
        from experiments.round15.head import load_light

        step_filter = load_light()
    edit_filter = None
    if args.micro_edits:
        if not args.revisions or args.no_ai:
            p.error("--micro-edits requires --revisions and cannot be used with --no-ai")
        from experiments.round10.micro import load

        edit_filter = load()
    if args.model == "light" and not any((guide, approach_filter, pack_goal_filter, stock_filter, door_filter, meal_filter, ground_edit_filter, ground_slot_filter, pickup_filter, step_filter, edit_filter)):
        p.error("--model light requires a local classifier such as --light-doors")
    os.umask(0o077)
    if not shutil.which("tmux"):
        sys.exit("找不到 tmux。请先安装 tmux。")
    address = f"{HOST}:{args.port}"
    url = f"http://{address}/"
    entry = url + "#practice" if args.practice else url
    try:
        s = ThreadingHTTPServer((HOST, args.port), Handler)
    except OSError:
        if args.open:
            with urllib.request.urlopen(url + "health", timeout=3) as r:
                if json.load(r).get("application") == "nh-cn-v1":
                    show(entry)
                    return
        raise
    s.address = address
    s.lock = threading.Lock()
    s.token = secrets.token_hex(24)
    s.game = Adventure(
        args.profile,
        ai=not args.no_ai and args.model != "light",
        model=args.model,
        fast_tty=args.fast_tty,
        role=args.role,
        review_context=args.review_context,
        dialogue_mode=args.dialogue or args.portions,
        portions=args.portions,
        reserves=args.reserves,
        revisions=args.revisions,
        transfer_previews=args.transfer_previews,
        tuned_previews=args.tuned_previews,
        pack_goals=args.pack_goals,
        pack_goal_filter=pack_goal_filter,
        direct_goals=args.direct_goals,
        tuned_requests=args.tuned_requests,
        stock_goals=args.stock_goals,
        tuned_goals=args.tuned_goals,
        paired_edits=args.paired_edits,
        tuned_pairs=args.tuned_pairs,
        glances=args.glances,
        route_steps=args.route_steps,
        step_filter=step_filter,
        ground_pickups=args.ground_pickups,
        pickup_filter=pickup_filter,
        ground_followups=args.ground_followups,
        reuse_floor=args.reuse_floor,
        meal_review=args.meal_review,
        meal_list=args.meal_list,
        key_help=args.key_help,
        guide=guide,
        door_review=args.door_review,
        watch_turns=args.watch_turns,
        walk_edits=args.walk_edits,
        spoken_walk=args.spoken_walk,
        stair_walk=args.stair_walk,
        spoken_targets=args.spoken_targets,
        resume_walk=args.resume_walk,
        pet_wait=args.pet_wait,
        avoid_retrace=args.avoid_retrace,
        door_walk=args.door_walk,
        gold_walk=args.gold_walk,
        gold_choice=args.gold_choice,
        pack_counts=args.pack_counts,
        stock_counts=args.stock_counts,
        stock_take=args.stock_take,
        recount=args.recount,
        stock_filter=stock_filter,
        collect_gold=args.collect_gold,
        arrival_gold=args.arrival_gold,
        door_filter=door_filter,
        pickup_settings=args.pickup_settings,
        tuned_settings=args.tuned_settings,
        letter_edits=args.letter_edits,
        gear_dialogue=args.gear_dialogue,
        spoken_commands=args.spoken_commands,
        approach_filter=approach_filter,
        meal_filter=meal_filter,
        fast_meals=meal_filter is not None,
        ground_roles=args.ground_roles,
        ground_slot_filter=ground_slot_filter,
        ground_edit_filter=ground_edit_filter,
        routes=args.routes,
        check_routes=args.check_routes,
        locates=args.locates,
        check_locates=args.check_locates,
        edit_filter=edit_filter,
    )
    s.practice = Practice(s.game.study, s.game.recognize)
    print(
        "NetHack in Words · NetHack 5.0.0  "
        + url
        + "\n请在浏览器中操作。结束时先存档，再关闭这个终端窗口。",
        flush=True,
    )
    if args.open:
        show(entry)
    try:
        s.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        s.game.tty.close()
        s.server_close()


if __name__ == "__main__":
    main()
