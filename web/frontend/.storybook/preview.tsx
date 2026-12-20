import type { Preview } from "@storybook/react";
import "@fontsource-variable/sora/wght.css";
import "../src/index.css";
import "../src/pages/shop/shop.css";

const preview: Preview = {
  parameters: {
    layout: "fullscreen",
    controls: { expanded: true },
  },
  decorators: [
    (Story) => (
      <div className="shop-app" style={{ padding: 24, minHeight: "100vh" }}>
        <Story />
      </div>
    ),
  ],
};

export default preview;
