import hooks from "eslint-plugin-react-hooks";
import ts from "typescript-eslint";

// The Rules of React as React Compiler checks them. What was already there on 2026-12-30 is listed in
// eslint-suppressions.json; new code may not add to it. After you fix some: npm run lint -- --prune-suppressions
export default [
  { ignores: ["dist"] },
  {
    files: ["src/**/*.{ts,tsx}"],
    languageOptions: { parser: ts.parser },
    linterOptions: { reportUnusedDisableDirectives: "off" },
    plugins: { "react-hooks": hooks, "@typescript-eslint": ts.plugin },
    rules: {
      ...Object.fromEntries(Object.keys(hooks.configs.flat.recommended.rules).map((rule) => [rule, "error"])),
      "react-hooks/set-state-in-effect": "off", // loading data when a pane opens is the pattern here, and it works
    },
  },
];
