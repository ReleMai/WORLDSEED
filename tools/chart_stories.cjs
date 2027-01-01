// Authoring only. Rebuild with inkjs 2.4.1 on NODE_PATH. No game or save data is sent anywhere.
const fs = require("node:fs");
const path = require("node:path");
const { Compiler, Story } = require("inkjs/full");
const source = fs.readFileSync(path.join(__dirname, "town_stories.ink"), "utf8");
const compiler = new Compiler(source);
const bytecode = compiler.Compile().ToJson();
if (compiler.errors.length || compiler.warnings.length)
    throw Error([...compiler.errors, ...compiler.warnings].join("\n"));

// Play every branch from a fresh start. The exported lines and tags are data
// for the Python command handlers, which alone resolve geography and costs.
function play(indices) {
    const story = new Story(bytecode);
    let text = story.ContinueMaximally();
    for (const index of indices) {
        story.ChooseChoiceIndex(index);
        text = story.ContinueMaximally();
    }
    const result = {};
    if (indices.length > 4) throw Error("Unexpected dialogue cycle");
    for (const choice of story.currentChoices) {
        const [id, ...tags] = choice.tags;
        if (!id || id in result) throw Error("Invalid choice ID " + id);
        result[id] = {label: choice.text, tags, ...play([...indices, choice.index])};
    }
    return {text: text.trim(), ...(story.currentChoices.length ? {choices: result} : {})};
}
const tree = play([]).choices;
// The writing desk runs in Ink like any other branch. Its briefs are for the
// writer only. No prompt, draft or generation service ships with the game.
const desk = tree.writing.choices;
delete tree.writing;
if (process.argv.includes("--prompts")) {
    for (const section of Object.values(desk)) {
        console.log("\n## " + section.label + "\n\n" + section.text + "\n");
        for (const entry of Object.values(section.choices))
            console.log("- **" + entry.label + "** — " + entry.text);
    }
    process.exit(0);
}
const data = path.join(__dirname, "../worldseed/data");
const books = JSON.parse(fs.readFileSync(path.join(data, "reading_stories.json"), "utf8").replace(/^\uFEFF/, ""));
for (const [id, book] of Object.entries(tree.books.choices)) {
    const row = books.find(row => row.id === "story:" + id);
    if (!row || book.label !== row.title || book.text.split("\n").length < 4 || book.text.split(/\s+/).length < 110)
        throw Error("Incomplete manuscript " + id);
    [row.text, ...row.leaves] = book.text.split("\n");
}
console.log(Object.entries(tree).map(([id, row]) => id + " " + Object.keys(row.choices).length).join(", "));
delete tree.books;
for (const [file, result] of [["town_stories.json", tree], ["reading_stories.json", books]]) {
    const out = JSON.stringify(result, null, 2) + "\n";
    const target = path.join(data, file);
    if (process.argv.includes("--check")) {
        if (out !== fs.readFileSync(target, "utf8").replaceAll("\r\n", "\n")) throw Error("Rebuild " + file);
    } else fs.writeFileSync(target, out);
}
