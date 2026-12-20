# NetHack in Words

[![License: MITNC-1.0](https://img.shields.io/badge/License-MITNC--1.0-red.svg)](LICENSE)
[![macOS](https://img.shields.io/badge/macOS-silver.svg)](https://www.apple.com/macos/)
[![Python](https://img.shields.io/badge/Python-3.10%2B-blue.svg)](https://www.python.org/)

English | [中文](README_ZH.md)

Play the original NetHack 5.0.0 on macOS by typing commands in Chinese. For example, type `摘下左手的戒指` (“remove the ring on my left hand”). The client checks which ring you are wearing and looks up its current inventory letter.

![A NetHack opening room with gold below the player and a Chinese command to move down one square](docs/first-turn.png)

In this game, `往下走一步` moves onto three gold pieces. Type `捡起来` to pick them up. Each game generates a new map.

## What it does

- Reads the terminal screen of the original game and translates one request at a time into keystrokes. You choose each action. No NLE installation is required.
- Matches visible item names and equipment slots. If several items match, choose one or cancel.
- Handles common commands offline. An optional local model on Apple silicon can suggest actions for unfamiliar phrasing. No API key is required.

## Quick start

For a first game, follow the steps below and keep the terminal open. There are two launchers with separate saves.

| Launcher | Use it for | Local port |
| --- | --- | --- |
| [中文试玩.command](中文试玩.command) | Start a regular game and try a command like `往下走一步`. | 18767 |
| [最新试玩.command](最新试玩.command) | Try [map queries and route previews](#playing-in-chinese) with a separate Archeologist save. | 18781 |

Install the Xcode Command Line Tools with `xcode-select --install` if needed. You also need Homebrew, Python 3.10 or later and tmux.

```sh
brew install python tmux bison flex
git clone https://github.com/freanocank/nethack-in-words.git
cd nethack-in-words
./中文试玩.command
```

On first launch, the script downloads [NetHack 5.0.0](https://www.nethack.org/download/5.0.0/) and [Lua 5.4.8](https://www.lua.org/ftp/), verifies their SHA-256 checksums and builds them in `.local/`. Leave the terminal open while you play in the [local browser](http://127.0.0.1:18767/). Double-click **中文试玩.command** to return. After setup, `python3 server.py --no-ai --open` starts the client with rules alone.

## Playing in Chinese

To try the newest features together, double-click [最新试玩.command](最新试玩.command) and keep its terminal open. The [local trial](http://127.0.0.1:18781/) uses a separate Archeologist save in `.local/最新试玩/`. Map queries and counted transfers work offline without weights.

1. Ask `宠物在哪` (where’s my pet?). A teal circle marks its position. Click the circle to read the original description.
2. Try `标出地上的金币` (mark gold on the ground). If several symbols match, the map highlights all of them. Select **全图** for targets outside the current view.
3. Click a floor tile and ask `到那里怎么走` (how do I get there?), or click **预览路线**. A dashed line and directions show a possible route. Your character stays put.
4. With the route visible, say `沿路线走一步` (take one step along the route). Check the direction, then select **确定** to try that step or **取消** to stay put. In single-step mode, confirm each step separately.
5. Try `把一份口粮放进麻袋` (store one ration), then `多存一份` (store one more). Check the quantities, then confirm or cancel.
6. Select **看脚下** to list items on your tile. If a sack and rations share the tile, say `只捡起一份口粮` (pick up one ration) and check the quantity before confirming. A name without a count selects the whole stack.
7. You can refer to the [last list](experiments/round18/README.md) in your next command. If it starts with three rations, say `捡第一项` (pick up the first entry), then `地上留一份` (leave one on the floor). The proposal changes to two. You can adjust it again before choosing **确定** or **取消**. You can also [give both counts](experiments/round19/README.md) in one reply, such as `拿两份，地上留一份` (take two, leave one).
8. Ask `看看能吃什么` (what food am I carrying?). With one supported stack, try `吃它` (eat one). With several, [select a row](experiments/round22/README.md) or say `吃第二项` (eat one from the second row), then `换下一个吃` (switch to the next row). Check the letter before confirming. The [meal checks](experiments/round20/README.md) skip floor food and report interrupted meals. The list does not guarantee food safety. With the optional [local classifier](experiments/round21/README.md), try `好吧，这顿吃份口粮` (let’s have a ration this time).
9. Inspect an [adjacent door](experiments/round23/README.md) by clicking it, or say `请把右下方那扇门推开` (open the door to my lower right). Check the direction and coordinates. **确定** tries once. A locked door stays locked. With the [local door classifier](experiments/round24/README.md), try `劳驾，替我把左上那扇门推开` (please open the door to my upper left).

The optional [keyboard guide](experiments/round25/README.md) answers questions such as `开右边的门按什么键` (which keys open the door on my right?). **填入例句** puts an example in the input box for you to edit. With [route previews](experiments/round26/README.md) enabled, click a floor tile and ask `回到我刚才看的那格得按哪些键呀？` (which keys take me to that square?). Each leg shows a direction, key and step count. The character stays put. Keyboard help remains off by default because it can still misread questions.

The optional [local how-to guide](experiments/round27/README.md) also understands some questions without an explicit request for keys. Ask `西南方向迈一步要输啥？` (what do I type to step southwest?) to see `b`. It uses a small character classifier and can miss unfamiliar wording.

Try the [smaller local guide](experiments/round28/README.md) with `--dual-guide`. Ask `怎么开我左下方那个门啊` (how do I open the door to my lower left?) to see `o`, then `b`. The optional guide runs on the Python standard library after training. It can miss questions or show an unrelated tip.

The optional [guide for questions with context](experiments/round29/README.md) handles relative directions. With `--context-guide`, asking `我站在门南侧，开门按哪个键` (I’m south of the door. Which keys open it?) shows `o` then `k` for north. It uses your words and does not check the map.

With [relative door commands](experiments/round30/README.md) enabled by `--door-review`, `我在门左边，先看看门` (I’m left of the door. Look at it first.) inspects the square to your right. Opening or closing the door requires confirmation of the target.

The [local door classifier](experiments/round31/README.md) also handles `有一扇门在我的东北面，关紧一点吧` (there’s a door to my northeast, close it tight). With `--light-doors`, a blocked attempt stops after one try.

In [最新试玩.command](最新试玩.command), try `搜五次，有怪就停` (search up to five times, stop if a creature appears). After confirmation, [each turn is checked](experiments/round32/README.md) for visible creature symbols, messages and status changes. Hidden creatures can still hurt you.

To [rest until you recover](experiments/round33/README.md), say `等到满血` or `最多等八回合，血量回到15就停` (wait up to eight turns for 15 HP). The default limit is 20 turns. Losing HP stops the wait.

You can also say `原地喘口气，把血养满吧` (catch your breath here until you reach full HP). [Tests of conversational requests](experiments/round34/README.md) favored matching the complete sentence, so this feature runs offline without additional weights.

After previewing a route, try `沿路线走到下楼梯，最多四步，有怪就停` (follow the route toward the downstairs for up to four steps, stopping if a creature appears). [Each square is inspected](experiments/round35/README.md) before moving. One confirmation covers at most 20 steps and never changes floors intentionally.

While the walk is awaiting confirmation, say `改成两步` (set the total to two steps) or `少走一步` (take one fewer step). The [revised endpoint](experiments/round36/README.md) appears on the map. You stay put until you confirm.

For an even number of steps, try `先走一半吧` (go halfway for now). [Tests of spoken changes](experiments/round37/README.md) compared two local MiniLM variants with full-sentence matching. The launcher uses the latter, so these changes work without model weights.

You can also ask `走到下楼梯，有怪就停` (walk to the downstairs and stop if a creature appears). When a single matching staircase is visible, the game [draws the route and asks for confirmation](experiments/round38/README.md) in one exchange.

Try `走到左边那堆金币，有怪就停` to [walk to the gold on your left](experiments/round39/README.md). If several piles match, narrow it down with a direction such as `左上` (upper left). Confirm the route to move. The final step leaves the gold on the ground even with autopickup on.

Say `去捡右边那堆金币` to [walk over and review a pickup](experiments/round40/README.md). `确定` approves only the walk. At the pile, say `地上留一枚` to leave one coin behind, then select `确认拾取` to take the rest.

If several piles match, [choose a pile](experiments/round41/README.md) by clicking its coordinates or saying `第 2 堆`. To change the quantity too, try `左下那堆，拿一枚`. Review the route before walking.

Ask `身上带了几份口粮？` to count food rations in your inventory. After putting one in a sack, ask again. [Opening scenarios](experiments/round42/README.md) show how to check the two quantities separately.

Ask `口粮一共几份，分别在哪？` to [count rations in three places](experiments/round43/README.md). The client checks your inventory, carried sack and the square underfoot. If a location cannot be verified, it leaves the total out.

After counting, say `从麻袋拿一份` or `从地上捡一份` to [choose a source](experiments/round44/README.md). Review the item and amount before confirming.

Try `帮我确认一下脚下现在的口粮数量`. The [local count classifier](experiments/round45/README.md) can offer an editable question when uncertain. Click to fill it in, then press Enter to check the current count.

After a verified transfer, ask `现在还剩多少` for [fresh counts](experiments/round46/README.md) across your pack, sack and tile, or `那麻袋里呢` to check just the sack.

Say `走到门边，有怪就停` to [preview a walk to a possible door](experiments/round47/README.md). After you confirm, the client checks the `+` before moving. Opening the door requires a separate confirmation.

With the [local approach classifier](experiments/round48/README.md) installed, try `先帮我往门边挪过去`. The model only judges whether you asked to move. The client uses your stated direction and step limit and still asks for confirmation.

The same model also understands `带我走到下楼梯那里，先不下楼` and `挪到金币那儿就行，别捡`. [Confirming the walk](experiments/round49/README.md) leaves you on the target tile without changing floors or picking up gold.

After a partial walk, say `继续去刚才那儿` or click `重算到原目标的路线` to [plan another segment](experiments/round50/README.md) if the destination is still visible. Check the new route and step limit before confirming. Any earlier pickup request expires.

If a pet blocks your route, compare the detour with [waiting one turn](experiments/round51/README.md). `等宠物一回合，再重算路线` asks for confirmation before spending a turn. Review any new route separately before moving.

[Resuming a walk](experiments/round52/README.md) avoids cells already visited on the way to this destination. If you want to backtrack, say `允许走回头路，继续去刚才那儿` and review the route. Permission lasts for one segment.

After walking onto gold, say `只拿两枚` or `地上留一枚` in your next message. [Check the amount to take and leave](experiments/round53/README.md), then click `确认拾取`. The walk never authorizes a pickup.

Try `先替我将一份口粮搁在脚边吧` to set one ration down. The [spoken command comparison](experiments/round54/README.md) covers 13 actions, including putting armor back on.

After `摘下软呢帽`, try `把它改到 Z 栏` to assign the hat an unused inventory letter. Confirm the change, then say `戴回去` to [put it back on using the new letter](experiments/round55/README.md).

If an inventory letter is taken, say `换个空位` to [find a free letter](experiments/round56/README.md). To change a proposed lowercase letter to uppercase, say `改成大写` before confirming.

Ask `自动拾取开着吗` to [check automatic pickup](experiments/round57/README.md). If it is off, say `那就打开吧` and confirm. To restore the previous setting, say `恢复刚才的设置` and confirm again.

While a transfer is awaiting confirmation, say `不是存一份，是留一份` to [change how many you keep](experiments/round58/README.md). Check both counts before confirming.

While deciding whether to move food, click `预览数量` to [see both counts before and after the transfer](experiments/round59/README.md). Changing the amount clears the preview. Click `确定` to move the food.

While waiting to confirm a transfer, say `麻袋里补到三份` to [set the final total](experiments/round60/README.md). If the sack already holds one ration, the game asks you to confirm moving two.

You can also [start with the final total](experiments/round61/README.md). Say `麻袋里补到三份口粮` to top up your sack or `从麻袋里把背包的口粮补到两份` to restock your pack. Check the proposed move before confirming.

To [restock from the ground](experiments/round62/README.md), say `从脚下把背包里的口粮补到三份`. If you already have one ration, the game offers to pick up two. You can change the total before confirming.

See the [location tests](experiments/round13/README.md), [route previews](experiments/round14/README.md), [single-step checks](experiments/round15/README.md), [picking from a pile](experiments/round16/README.md) and [changing the count](experiments/round17/README.md). The examples below also work in the standard client.

The gold `@` marks your character. Click a symbol for its Chinese description or select **全图** for the explored map. Click an inventory item for its original name and available actions. Press Enter to submit a command and ↑ or ↓ to recall earlier inputs.

| Try typing | What it means | What to expect |
|---|---|---|
| `观察周围` | Look around | Describes visible surroundings without spending a turn. |
| `搜索三次` | Search three times | Spends turns searching nearby squares. A prompt can interrupt the search. |
| `往东走两步` | Move two squares east | Moves one step at a time. Walls and creatures may interrupt movement. |
| `脱下盾牌` | Take off the shield | Checks the equipment change and reports any change in armor class. |
| `喝棕色药水` | Drink the brown potion | Checks the visible description and asks for confirmation. |
| `看看背包里的口粮` | Count carried rations | Shows matching stacks and their inventory letters without spending a turn. |
| `放下一份口粮` | Drop one ration | Shows the proposed amount and stack size. Confirm to drop one. |
| `打开箱子` | Open a container underfoot | Starts the original interaction. Follow-up menus may need manual input. |

Movement, waiting and searching accept counts from 1 to 20. The map can contain remembered terrain. Interruptions do not guarantee safety.

If a sentence goes unrecognized, choose **修改原句** to edit it. For some longer inputs, **只填入** copies the second part into the command field. Review the text and press Enter to submit it.

<details>
<summary>Earlier map and inventory trials</summary>

### Inspect a map symbol

Open [远看试玩.command](experiments/round11/远看试玩.command) to start the [map inspection trial](http://127.0.0.1:18780/). Ask `右上角是什么` (what’s one square northeast?) or `看看宠物` (look at my pet). You can also click a visible symbol. A `+` might be a door or a spellbook. The client checks that square in NetHack and displays the original description alongside a Chinese gloss when available. If several squares match, click one. The trial has a separate save in `.local/远看试玩/`. See the [tests and limitations](experiments/round11/README.md). See the [paired cursor latency measurements](experiments/round12/README.md) for nearby and distant squares.

### Try a carried sack

Double-click [麻袋试玩.command](experiments/scenarios/麻袋试玩.command) to [start an Archeologist](http://127.0.0.1:18769/) with a separate save in `.local/麻袋试玩/`. Type `把口粮放进麻袋` to stash the rations, `看看麻袋里有什么？` to inspect the contents and `从麻袋里拿出口粮` to retrieve them. You confirm each transfer. This works without a model and supports a single identified ordinary sack, a single menu page and whole stacks. See the [play test and limits](experiments/scenarios/README.md).

Open [分装试玩.command](experiments/round8/分装试玩.command) for the [split-stack trial](http://127.0.0.1:18777/). Say `把一份口粮放进麻袋`, then `改成两份` and confirm with `确定`. Now try `从麻袋里取出一份口粮`. The client opens the game menu to check the stack before you confirm. You can cancel with `取消`. Counted transfers work offline without model weights. This game uses its own profile in `.local/分装试玩/`. See [tests and limitations](experiments/round8/README.md).

To keep a specific amount, open [余量试玩.command](experiments/round9/余量试玩.command) and try `身上留一份口粮` in the [separate game](http://127.0.0.1:18778/). Choose `放进麻袋` or `放到地上`, then check both the amount you keep and the amount you move. Say `改成留两份` to change the remainder, or `取消` to cancel. You can also ask `麻袋里留一份口粮，其余的取出来` if the sack contains more than one ration. This trial uses its own save in `.local/余量试玩/`. See [tests and model comparison](experiments/round9/README.md).

For [consecutive edits](http://127.0.0.1:18779/), launch [改口试玩.command](experiments/round10/改口试玩.command). Say `把一份口粮放进麻袋`, then `多存一份` to store one more, or `多留一份` to keep one more. Each edit updates the two counts in the current proposal. Confirm once with `确定`, or cancel with `取消`. This trial has a separate save in `.local/改口试玩/`. See the [model comparison and limitations](experiments/round10/README.md).

</details>

## Prompts and limits

Check the proposed action, item and quantity before pressing **确定**. Choose **取消** to cancel a pending choice. Item letters are case-sensitive. Press Enter or **继续** at a message break. On supported item menus, **全选本页** checks just the current page. **下一页** only advances when another page exists. Choose **确认提交** to submit. Switch to **原版按键** for other menus, cursor positioning or naming, then **返回中文** to resume. Original messages remain in English. Completed actions cannot be undone.

## Saves and privacy

Choose **存档**, confirm and wait for **进度已保存** before closing the terminal. **Closing the browser does not save the game.** Normal NetHack death rules apply.

The default character is Hero, a lawful dwarven Valkyrie. The client skips the tutorial and disables automatic pickup, opening and unlocking. To choose a name before the first game, put 1–12 English letters in `.local/中文游玩/player.txt`. Keep that name to resume. Saves live in `.local/中文游玩/game/save/`.

**记录** shows the latest 100 actions from this session. Local logs in `.local/中文游玩/记录/*.jsonl` include inputs, model suggestions, raw keys, screens and turns. Avoid entering private information and review logs before sharing them.

After setup, **NetHack.command** starts the original terminal game. **旧版终端.command** opens an earlier terminal experiment. These two launchers share a separate game directory. Avoid running both with the same character name.

## Optional local model

On Apple silicon, the launcher checks for `~/venvs/mlx-vlm/bin/python`. To create this environment, run

```sh
python3 -m venv ~/venvs/mlx-vlm
~/venvs/mlx-vlm/bin/python -m pip install 'mlx-vlm==0.7.1'
```

Place the [4-bit MLX weights for Qwen3.5-4B](https://huggingface.co/mlx-community/Qwen3.5-4B-MLX-4bit/tree/32f3e8ecf65426fc3306969496342d504bfa13f3), tokenizer and configuration under `~/Models/mlx/Qwen3.5-4B-MLX-4bit/` with `config.json` at the top level. Save and restart the service to see model status. The launcher does not download model weights.

Only unrecognized requests reach the model, which receives the current sentence. The client checks directions, counts and inventory letters. Model suggestions that change the game require confirmation.

On 74 Chinese development examples, Qwen3.5-4B matched 51 before validation and 64 after validation. Warm median inference took 510 ms. These numbers cover single requests, including cases where the client should abstain. See the [model comparison and failure cases](eval/README.md).

## Low-latency experiment and feedback

<details>
<summary>Model setup and previous experiments</summary>

After [preparing MiniLM and training the task heads](experiments/encoder/README.md), double-click **低延迟实验.command** to open a [separate session](http://127.0.0.1:18768/). Its saves and labels live in `.local/低延迟实验/`. The standard launcher keeps its own model and profile.

For inventory and sack transfers, double-click [优化试玩.command](experiments/round2/优化试玩.command) to open the [Archeologist session](http://127.0.0.1:18770/). It uses a separate save and prefers the second MiniLM checkpoint, falling back to the first checkpoint or local rules. Try `包太重了，放下一份口粮`. See the [training instructions, first attempts and regression results](experiments/round2/README.md).

To try a request with background information, open [语境试玩.command](experiments/round3/语境试玩.command) and enter `背囊勒得肩膀疼，放下一份口粮` in the [context trial](http://127.0.0.1:18771/). Review the extracted request first, then check the item and quantity. This session has its own save. Rules handle the new two-clause requests even without MiniLM. See the [classifier comparison and live game checks](experiments/round3/README.md).

Open [表达练习.command](experiments/round4/表达练习.command) to try [21 short scenarios](http://127.0.0.1:18772/#practice) without spending a turn. Write a request in your own words before seeing the target. Save a label and an optional second phrasing only if the target matches your intent. You can undo labels in **本地样本**. [Practice and offline evaluation](experiments/round4/README.md) run locally. Nothing is uploaded or trained automatically.

After [training the 36-action head](experiments/round5/README.md), double-click [动作试玩.command](experiments/round5/动作试玩.command) to open a [separate local game](http://127.0.0.1:18774/). Try `查一下我现在的钱数`. Check the proposed action before confirming. The model shares the existing MiniLM encoder and uses a separate save in `.local/动作试玩/`. This earlier trial only transfers whole stacks.

Open [对话试玩.command](experiments/round6/对话试玩.command) for the [dialogue trial](http://127.0.0.1:18775/). Enter `查看口粮的详情`, then `把它放进麻袋`. Check the named stack and cancel with `取消`. You can also say `放下一份口粮` and change it to `改成两份` before confirming. A follow-up always needs a fresh confirmation. This trial reuses the 36-action model, keeps a separate profile in `.local/对话试玩/` and excludes follow-ups from standalone training examples. See [dialogue tests and limitations](experiments/round6/README.md).

For less scripted phrasing, open [口语试玩.command](experiments/round7/口语试玩.command) and check that the [spoken Chinese trial](http://127.0.0.1:18776/) shows `口语`. Try `放下一份口粮` followed by `总共放两份吧`. The proposal should change from one ration to two. Use `取消` to keep the whole stack. This trial adds a small classifier to the local MiniLM model and uses its own profile in `.local/口语试玩/`. On 60 new synthetic requests it matched 32, up from 14 in the dialogue trial. See [setup, comparisons and limitations](experiments/round7/README.md).

</details>

Use **实验** to preview predictions, see timings and export reviewed JSONL examples. In **记录**, mark a prediction as correct or correct the label. Preview mode also lets you label without executing. See the [action schema](docs/actions.md) and [model evaluation](experiments/README.md).

## Development

With `NH_REAL=1`, integration tests start temporary NetHack games and clean them up afterwards.

```sh
NH_REAL=1 python3 -B -m unittest -v test_readme test_sacks test_client test_study test_real test_intents test_inventory test_surroundings test_conversation test_menu_page eval.test_model_contract
node --check web/game.js
node --check web/practice.js
```

## License

The original client code, scripts, tests and documentation are available under the [MITNC-1.0 License](LICENSE). This independent project does not bundle NetHack, Lua, game binaries or model weights. Each upstream project retains its own license.
