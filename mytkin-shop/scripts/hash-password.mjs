import bcrypt from "bcryptjs";

const password = process.argv[2];
if (!password || password.length < 8) {
  console.error('Использование: npm run admin:hash -- "пароль-не-короче-8-символов"');
  process.exit(1);
}
const hash = bcrypt.hashSync(password, 12);
// base64, чтобы символы "$" из bcrypt не раскрывались загрузчиком .env
console.log(`ADMIN_PASSWORD_HASH="${Buffer.from(hash).toString("base64")}"`);
