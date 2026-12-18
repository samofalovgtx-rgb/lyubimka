/**
 * Хранилище файлов. Сейчас — локальная папка public/uploads.
 * Чтобы перейти на облако (S3, R2, GCS), реализуйте этот интерфейс
 * и верните новую реализацию из getStorage() в ./index.ts.
 */
export interface FileStorage {
  put(key: string, data: Buffer, contentType: string): Promise<void>;
  read(key: string): Promise<Buffer | null>;
  deleteMany(keys: string[]): Promise<void>;
  /** Публичный URL файла */
  url(key: string): string;
}
