import { createRequire } from "node:module";
import { resolve } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const require = createRequire(resolve("package.json"));
const { Client } = await import(pathToFileURL(require.resolve("@modelcontextprotocol/sdk/client/index.js")));
const { StdioClientTransport } = await import(pathToFileURL(require.resolve("@modelcontextprotocol/sdk/client/stdio.js")));

const toolName = process.argv[2];
const toolArguments = JSON.parse(process.argv[3]);
const client = new Client({ name: "harness-lab", version: "0.1.0" });

try {
  await client.connect(new StdioClientTransport({
    command: process.execPath,
    args: ["dist/server.js"],
    env: {
      ...process.env,
      COURSE_MATERIALS_ROOT: process.env.COURSE_MATERIALS_ROOT ?? fileURLToPath(new URL("./fixtures", import.meta.url)),
      CHOKIDAR_USEPOLLING: "1",
    },
  }));

  const response = await client.callTool({
    name: toolName,
    arguments: toolArguments,
  });

  if (response.isError) {
    throw new Error(JSON.stringify(response.content));
  }

  const result = JSON.parse(response.content[0].text);
  console.log(JSON.stringify(result));
} finally {
  await client.close();
}