fn main() {
    let mut text = String::from("0");
    for i in 0..std::hint::black_box(400000) {
        text.push_str("كلمة"); text.push_str(&(i % 1000).to_string()); text.push(' ');
    }
    println!("{}", text.chars().count());
    let mut count = 0usize;
    for _ in 0..20 { count += text.matches("كلمة77 ").count(); }
    println!("{}", count);
    let replaced = text.replace("كلمة5", "ك");
    println!("{}", replaced.chars().count());
}
