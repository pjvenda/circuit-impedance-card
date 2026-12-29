import { css } from "lit";

/** Fields, buttons and questions, as on the diagram and the tools below it */
export const formStyles = css`
  a {
    color: var(--primary-color, #03a9f4);
  }
  h4 {
    margin: 12px 0 4px;
    font-size: 14px;
    font-weight: 500;
  }
  .fields {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(190px, 1fr));
    gap: 12px;
    align-items: start;
  }
  label,
  .sensors {
    display: flex;
    flex-direction: column;
    gap: 4px;
    min-width: 0;
    font-size: 13px;
  }
  .wide {
    grid-column: 1 / -1;
    margin-top: 12px;
  }
  .yes {
    flex-direction: row;
    align-items: flex-start;
  }
  .yes small {
    display: block;
  }
  input:not([type="checkbox"]),
  select,
  textarea {
    box-sizing: border-box;
    width: 100%;
    min-height: 38px;
    padding: 8px;
    font: inherit;
    font-size: 14px;
    color: var(--primary-text-color, #212121);
    background: var(--secondary-background-color, #f3f3f3);
    border: 1px solid var(--divider-color, #ddd);
    border-radius: 4px;
    color-scheme: light dark;
  }
  details {
    margin-top: 12px;
    border-top: 1px solid var(--divider-color, #ddd);
  }
  summary {
    padding: 10px 0;
    font-weight: 500;
    cursor: pointer;
  }
  button {
    padding: 8px 16px;
    font: inherit;
    font-size: 13px;
    font-weight: 500;
    color: var(--primary-text-color, #212121);
    background: none;
    border: 1px solid var(--divider-color, #ddd);
    border-radius: 18px;
    cursor: pointer;
  }
  button:disabled {
    opacity: 0.5;
    cursor: default;
  }
  button.main {
    color: var(--text-primary-color, #fff);
    background: var(--primary-color, #03a9f4);
    border-color: var(--primary-color, #03a9f4);
  }
  button.danger {
    color: var(--error-color, #db4437);
    border-color: var(--error-color, #db4437);
  }
  :focus-visible {
    outline: 2px solid var(--primary-color, #03a9f4);
    outline-offset: 1px;
  }
  .ask {
    margin: 12px 0;
    padding: 10px 12px;
    font-size: 14px;
    border-left: 4px solid var(--warning-color, #ffa600);
  }
  .problem {
    border-left-color: var(--error-color, #db4437);
  }
  .ask p {
    margin: 0 0 8px;
  }
  .ask button {
    margin: 0 8px 4px 0;
  }
  ul {
    margin: 0;
    padding-left: 20px;
    font-size: 13px;
  }
  .help,
  small {
    font-size: 12px;
    color: var(--secondary-text-color, #666);
  }
`;
