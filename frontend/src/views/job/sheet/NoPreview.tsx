/** Better no picture than one that is not what will be delivered. */
export function NoPreview({ filename }: { filename: string }) {
  return <p>{`${filename} cannot be shown here. Download it to open it.`}</p>;
}
