import { expect, test } from "@playwright/test";

test("launches and resolves the payment-captured order-missing scenario", async ({
  page,
}) => {
  await page.goto("/");

  await expect(page.getByRole("heading", { name: "Incidents" })).toBeVisible();
  await page.getByLabel("Scenario seed").fill(String(Date.now()));
  await page.getByRole("button", { name: "Launch scenario" }).click();

  const workspace = page.getByTestId("incident-workspace");
  await expect(
    workspace.getByRole("heading", { name: "Payment captured, order missing" }),
  ).toBeVisible();
  await expect(workspace.locator(".incident-status strong")).toHaveText(
    "resolved",
    {
      timeout: 30_000,
    },
  );
  await expect(
    workspace.getByLabel("Workflow recovery status").getByText("Succeeded"),
  ).toBeVisible();
  await workspace
    .getByRole("heading", { name: "Agent workflow" })
    .scrollIntoViewIfNeeded();
  await expect(workspace.getByText("Independent verifier")).toBeVisible();
  await expect(workspace.getByText("All invariants hold")).toBeVisible();
  await expect(workspace.getByText("Before resolution")).toBeVisible();
  await expect(workspace.getByText("Current state")).toBeVisible();
  await expect(workspace.getByText("create order").first()).toBeVisible();
});
