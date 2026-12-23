export function formatPrice(value?:string|number){
  if(value===undefined) return "—";
  const digits= +value<0.001?8:+value<1?5:+value<10?4:2;
  return Number(value).toLocaleString("en-US",{minimumFractionDigits:digits,maximumFractionDigits:digits});
}
