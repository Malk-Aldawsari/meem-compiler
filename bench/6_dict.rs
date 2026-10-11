use std::collections::HashMap;
fn main() {
    let n: i64 = std::hint::black_box(1000000);
    let mut map: HashMap<i64, i64> = HashMap::new();
    for i in 0..n { map.insert(i * 7919 % 10000019, i); }
    let mut sum = 0i64;
    for i in 0..n { sum += map[&(i * 7919 % 10000019)]; }
    let mut missing = 0i64;
    for i in 0..n { if !map.contains_key(&(10000019 + i)) { missing += 1; } }
    println!("{} {} {}", map.len(), sum, missing);
}
