import type { Meta, StoryObj } from "@storybook/react";
import { Badge, Card, Field, Notice } from "./ui";

const meta = {
  title: "Shop/Primitives",
} satisfies Meta;

export default meta;

export const Buttons: StoryObj = {
  render: () => (
    <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
      <button type="button" className="btn btn-primary">Gửi</button>
      <button type="button" className="btn btn-secondary">Agent</button>
      <button type="button" className="btn btn-ghost">Đăng xuất</button>
    </div>
  ),
};

export const ShopCard: StoryObj = {
  render: () => (
    <Card title="Công ty AI" actions={<Badge tone="ok">Sẵn sàng</Badge>}>
      <p className="shop-muted">Thuê hoặc dựng công ty trong cùng một app.</p>
    </Card>
  ),
};

export const Notices: StoryObj = {
  render: () => (
    <div className="shop-stack">
      <Notice kind="info">Câu trả lời thử khi chưa kết nối mô hình.</Notice>
      <Notice kind="ok">Đã lưu.</Notice>
      <Notice kind="error">Không gửi được yêu cầu.</Notice>
    </div>
  ),
};

export const TextField: StoryObj = {
  render: () => (
    <Field label="Tên shop" hint="Hiện trên workspace sau khi đăng nhập.">
      <input defaultValue="Nana Shop" />
    </Field>
  ),
};
